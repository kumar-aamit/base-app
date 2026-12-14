import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import lru_cache, partial
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from pydantic import BaseModel
from starlette.datastructures import UploadFile

from . import __version__, services
from .appspec import ICON_DIR, AppSpec, AppSpecError, load_app_spec
from .config import Settings
from .files import extract_text
from .health import CheckResult, check_aidefense, check_splunk, run_checks
from .hookrunner import HookError
from .llm import ModelError, complete_text
from .pin import tree_hash
from .runner import Blocked, RunError, RunResult, Runtime, load_runtime, run_screen
from .screens import ScreenError
from .status import (ASKS, LOAD_PROMPT, LOAD_REQUESTS, OFF_COOKIE, OFF_REASON, SWITCH_NAMES, SWITCHABLE, Stats,
                     all_nvidia, chips, intro, route, summary, switched_off, tile_groups, tiles)

HERE = Path(__file__).parent
LOGO_DIR = HERE / "static" / "vendor" / "logos"
# Simple Icons centre wide wordmarks in a 24 x 24 box; crop to the drawn area so they fill a badge.
LOGO_VIEWBOX = {"cisco": "0 5.67 24 12.65", "splunk": "0 8.44 24 7.12", "nvidia": "0 4.06 24 15.87"}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
HEALTH_TTL = 30.0  # seconds a platform service's health result is reused before it is checked again
log = logging.getLogger("baseapp")


@lru_cache(maxsize=None)
def _icon_svg(name: str) -> str:
    svg = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    return re.sub(r'class="[^"]*"', 'class="icon" aria-hidden="true"', svg, count=1)


def icon(name: str) -> Markup:
    return Markup(_icon_svg(name))


@lru_cache(maxsize=None)
def _logo_svg(name: str) -> str:
    svg = (LOGO_DIR / f"{name}.svg").read_text(encoding="utf-8")
    svg = re.sub(r"<title>.*?</title>", "", svg, flags=re.S)
    if name in LOGO_VIEWBOX:
        svg = svg.replace('viewBox="0 0 24 24"', f'viewBox="{LOGO_VIEWBOX[name]}"', 1)
    return svg.replace('role="img"', 'class="logo" aria-hidden="true" fill="currentColor"', 1)


def logo(name: str) -> Markup:
    """A product logo; the tile or label beside it carries the name, so the logo is hidden from screen readers."""
    return Markup(_logo_svg(name))


@lru_cache(maxsize=1)
def _static_fingerprint() -> str:
    return tree_hash(HERE / "static")[:10]


def static_url(path: str) -> str:
    """A /static URL that changes whenever any static file does, so browsers never reuse an old copy."""
    return f"/static/{path}?v={_static_fingerprint()}"


class RunRequest(BaseModel):
    inputs: dict[str, str] = {}
    example: int | None = None


def _load(settings: Settings) -> tuple[AppSpec, Runtime | None, str | None]:
    try:
        rt = load_runtime(settings)
        return rt.spec, rt, None
    except (AppSpecError, ScreenError, HookError) as exc:
        log.error("%s", exc)
        try:
            spec = load_app_spec(settings.app_dir)
        except AppSpecError:
            spec = AppSpec()
        return AppSpec(name=spec.name, mark=spec.mark, brand=spec.brand, site=spec.site), None, str(exc)


def _source_label(result: RunResult, ref: str) -> str | None:
    match = re.search(r"\d+", ref or "")
    if not match or not 1 <= int(match.group()) <= len(result.sources):
        return None
    p = result.sources[int(match.group()) - 1]
    return f"{p.source} › {p.heading}" if p.heading else p.source


def create_app(settings: Settings) -> FastAPI:
    spec, rt, config_error = _load(settings)
    site = spec.site or settings.site_name

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        for attr in ("http", "http_insecure"):
            client = getattr(app.state, attr, None)
            if client is not None:
                await client.aclose()

    app = FastAPI(title=spec.name, version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["icon"] = icon
    templates.env.globals["logo"] = logo
    templates.env.globals["static_url"] = static_url
    templates.env.globals["tile_groups"] = tile_groups
    templates.env.globals["status_summary"] = lambda all_tiles: summary(all_tiles, settings.mock)
    templates.env.globals["status_route"] = lambda all_tiles: route(all_tiles, site, settings.mock,
                                                                    all_nvidia(settings))

    def http_client(verify: bool = True) -> httpx.AsyncClient:
        """verify=False only for an on-site service whose *_INSECURE_TLS is 1, such as a self-signed collector."""
        attr = "http" if verify else "http_insecure"
        if getattr(app.state, attr, None) is None:
            setattr(app.state, attr, httpx.AsyncClient(verify=verify))
        return getattr(app.state, attr)

    stats = Stats()
    app.state.stats = stats
    indexes = rt.indexes if rt else {}

    def page_context(**extra) -> dict:
        screens = list(rt.screens.values()) if rt else []
        return {"spec": spec, "site": site, "config_error": config_error, "commit": settings.commit,
                "version": settings.version, "deployed": stats.deployed, "platform_version": __version__,
                "screens": screens, "lab_user": settings.lab_user,
                "aidefense": settings.aidefense.configured and not settings.mock, **extra}

    async def endpoints() -> list[services.Endpoint]:
        return await services.locate(settings, getattr(app.state, "resolver", None) or services.resolve)

    def off(request: Request) -> frozenset[str]:
        return switched_off(request.cookies.get(OFF_COOKIE))

    async def status_page(request: Request):
        known = {name: result for name, (result, _) in last_health.items()}
        return templates.TemplateResponse(request, "status.html", page_context(
            on_status=True, tiles=tiles(settings, site, stats, indexes, known, await endpoints(), off(request)),
            asks=ASKS, load_requests=LOAD_REQUESTS, intro=intro(settings, site)))

    async def screen_chips(screen, switched: frozenset[str]):
        return chips(screen, settings, site, stats, indexes.get(screen.name) if screen.knowledge else None,
                     await endpoints(), switched)

    last_health: dict[str, tuple[CheckResult, float]] = {}
    service_checks = {
        "AI Defense": lambda: check_aidefense(settings.aidefense, http_client(settings.aidefense.verify_tls)),
        "Splunk": lambda: check_splunk(settings.splunk, http_client(settings.splunk.verify_tls)),
    }

    def service_on(name: str) -> bool:
        svc = settings.aidefense if name == "AI Defense" else settings.splunk
        return svc.configured and not settings.mock

    def mark(name: str, ok: bool, detail: str) -> None:
        last_health[name] = (CheckResult(name, ok, detail, None), time.monotonic())

    async def service_health(name: str) -> CheckResult:
        """The service's last health result, checked again once it is older than HEALTH_TTL seconds."""
        cached = last_health.get(name)
        ttl = getattr(app.state, "health_ttl", HEALTH_TTL)
        if cached is None or time.monotonic() - cached[1] >= ttl:
            last_health[name] = (await service_checks[name](), time.monotonic())
        return last_health[name][0]

    async def all_checks() -> list[CheckResult]:
        rows = await run_checks(settings, http_client())
        names = [n for n in service_checks if service_on(n)]
        return rows + list(await asyncio.gather(*(service_health(n) for n in names)))

    async def model_checks() -> dict[str, CheckResult]:
        return {r.name: r for r in await all_checks()}

    async def send_event(event: dict) -> None:
        if not (await service_health("Splunk")).ok:
            stats.record_event("skipped")
            return
        try:
            await services.send_event(http_client(settings.splunk.verify_tls), settings.splunk, event)
        except services.ServiceError as exc:
            log.warning("%s", exc)
            mark("Splunk", False, str(exc))
            stats.record_event("failed")
        else:
            stats.record_event("sent")

    async def run_recorded(screen, inputs: dict[str, str], example: int | None, background: BackgroundTasks,
                           switched: frozenset[str] = frozenset()) -> RunResult:
        """One run, counted on the status page and, while Splunk is healthy, sent to it after the response.
        AI Defense checks the run only while its health check passes. A service in `switched` was switched off
        on System status: AI Defense is skipped with that reason, and no Splunk event is sent or counted."""
        endpoint = settings.smart if screen.model == "smart" else settings.fast
        report = partial(
            services.run_event, app=spec.name, version=settings.version, commit=settings.commit,
            lab_user=settings.lab_user, site=site, screen=screen.name, tier=screen.model, model=endpoint.model)
        skip = ""
        if service_on("AI Defense") and "aidefense" in switched:
            skip = OFF_REASON
        elif service_on("AI Defense"):
            check = await service_health("AI Defense")
            skip = "" if check.ok else f"health check failed ({check.detail})"
        event = None
        try:
            result = await run_screen(rt, screen, inputs, example, http_client(),
                                      http_client(settings.aidefense.verify_tls), skip_aidefense=skip)
        except Blocked as exc:
            stats.record_inspections(exc.inspections, blocked=True)
            event = report(outcome="blocked", inspections=exc.inspections, blocked_at=exc.stage,
                           rules=exc.verdict.rules, event_id=exc.verdict.event_id)
            raise
        except RunError:
            event = report(outcome="error")
            raise
        else:
            if result.aidefense_failed:
                mark("AI Defense", False, result.unchecked.removeprefix("answer not checked: "))
            stats.record_run(screen.name, result.total_ms, result.tokens)
            stats.record_inspections(result.inspections, unchecked=bool(result.unchecked))
            event = report(outcome="answered", total_ms=result.total_ms, model_ms=result.model_ms,
                           tokens=result.tokens, sources=len(result.sources), inspections=result.inspections,
                           unchecked=result.unchecked)
            return result
        finally:
            if event is not None and service_on("Splunk") and "splunk" not in switched:
                background.add_task(send_event, event)

    def screen_or_404(name: str):
        if rt is None or name not in rt.screens:
            raise HTTPException(status_code=404, detail=f"no screen named {name}")
        return rt.screens[name]

    async def form_inputs(request: Request, screen) -> tuple[dict[str, str], int | None]:
        form = await request.form()
        inputs = {}
        for field in screen.inputs:
            value = form.get(field.name)
            if isinstance(value, UploadFile):
                data = await value.read(MAX_UPLOAD_BYTES + 1)
                if not data:
                    continue
                if len(data) > MAX_UPLOAD_BYTES:
                    raise RunError(f"{field.label}: the file is larger than 2 MB")
                try:
                    inputs[field.name] = extract_text(value.filename or "upload.txt", data)
                except ValueError as exc:
                    raise RunError(f"{field.label}: {exc}") from None
            elif value is not None:
                inputs[field.name] = str(value)
        example = form.get("example")
        return inputs, (int(example) if isinstance(example, str) and example.isdigit() else None)

    @app.get("/health")
    @app.get("/healthz")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/version")
    async def version() -> dict:
        return {"commit": settings.commit, "version": settings.version, "platform": __version__,
                "app": spec.name, "config_error": config_error}

    @app.get("/api/checks")
    async def checks(request: Request):
        rows = [CheckResult("App", True, f"running {settings.commit[:7]}", None)]
        rows += await all_checks()
        if request.headers.get("hx-request"):
            if request.query_params.get("view") == "dot":
                switched = {SWITCH_NAMES[n] for n in off(request)}
                state = "fail" if any(r.ok is False and r.name not in switched for r in rows) else "ok"
                return HTMLResponse(f'<span class="dot dot-{state}" aria-hidden="true"></span>')
            return templates.TemplateResponse(request, "partials/checks.html", {"rows": rows})
        return [asdict(r) for r in rows]

    @app.get("/status/tiles", response_class=HTMLResponse)
    async def status_tiles(request: Request):
        return templates.TemplateResponse(request, "partials/tiles.html", {
            "tiles": tiles(settings, site, stats, indexes, await model_checks(), await endpoints(), off(request))})

    @app.post("/status/services/{name}", response_class=HTMLResponse)
    async def status_switch(request: Request, name: str):
        """Switches AI Defense or Splunk off or on for this browser's screen runs. Only htmx sends the header,
        so a form on another site cannot switch a guardrail off."""
        if name not in SWITCHABLE:
            raise HTTPException(status_code=404, detail=f"no service named {name}")
        if not request.headers.get("hx-request"):
            raise HTTPException(status_code=403, detail="switches are changed from the System status page")
        on = (await request.form()).get("on") == "1"
        switched = off(request) - {name} if on else off(request) | {name}
        response = templates.TemplateResponse(request, "partials/tiles.html", {
            "tiles": tiles(settings, site, stats, indexes, await model_checks(), await endpoints(), switched)})
        if switched:
            response.set_cookie(OFF_COOKIE, ".".join(sorted(switched)), max_age=31536000, path="/", samesite="lax")
        else:
            response.delete_cookie(OFF_COOKIE, path="/", samesite="lax")
        return response

    @app.post("/status/ask/{tier}", response_class=HTMLResponse)
    async def status_ask(request: Request, tier: str):
        if tier not in ASKS:
            raise HTTPException(status_code=404, detail=f"no model tier named {tier}")
        endpoint = settings.smart if tier == "smart" else settings.fast
        ctx = {"tier": tier, "endpoint": endpoint, "site": site, "mocked": settings.mock}
        if settings.mock:
            ctx.update(text=ASKS[tier]["mock"], ms=None, tokens=None)
        else:
            try:
                text, ms, tokens = await complete_text(
                    http_client(), endpoint, settings.api_key,
                    [{"role": "user", "content": ASKS[tier]["prompt"]}], tier=tier, max_tokens=160)
            except ModelError as exc:
                return templates.TemplateResponse(request, "partials/run_error.html", {"message": str(exc)})
            stats.tokens += tokens
            ctx.update(text=text, ms=ms, tokens=tokens)
        return templates.TemplateResponse(request, "partials/ask.html", ctx)

    @app.post("/status/load", response_class=HTMLResponse)
    async def status_load(request: Request):
        ctx = {"mocked": settings.mock, "endpoint": settings.fast, "n": LOAD_REQUESTS}
        if not settings.mock:
            async def one():
                return await complete_text(http_client(), settings.fast, settings.api_key,
                                           [{"role": "user", "content": LOAD_PROMPT}], tier="fast", max_tokens=8)
            results = await asyncio.gather(*(one() for _ in range(LOAD_REQUESTS)), return_exceptions=True)
            done = [r for r in results if not isinstance(r, BaseException)]
            errors = [str(r) for r in results if isinstance(r, ModelError)]
            if not done:
                return templates.TemplateResponse(request, "partials/run_error.html",
                                                  {"message": errors[0] if errors else "no request answered"})
            times = sorted(ms for _, ms, _ in done)
            stats.load_ms = times
            stats.tokens += sum(t for _, _, t in done)
            ctx.update(times=times, slowest=max(times), median=stats.load_median, failed=len(results) - len(done))
        return templates.TemplateResponse(request, "partials/load.html", ctx)

    @app.get("/api/screens")
    async def screens() -> list[dict]:
        return [{"name": s.name, "title": s.title, "examples": [e.label for e in s.examples]}
                for s in (rt.screens.values() if rt else [])]

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        if rt and rt.screens:
            return RedirectResponse(f"/s/{next(iter(rt.screens))}", status_code=303)
        return await status_page(request)

    @app.get("/status", response_class=HTMLResponse)
    async def status(request: Request):
        return await status_page(request)

    @app.get("/s/{name}", response_class=HTMLResponse)
    async def screen_page(request: Request, name: str):
        screen = screen_or_404(name)
        switched = off(request)
        context = page_context(screen=screen, current=name, chips=await screen_chips(screen, switched))
        if "aidefense" in switched:
            context["aidefense"] = False
        return templates.TemplateResponse(request, f"layouts/{screen.layout}.html", context)

    @app.post("/s/{name}/run", response_class=HTMLResponse)
    async def screen_run(request: Request, name: str, background: BackgroundTasks):
        screen = screen_or_404(name)
        try:
            inputs, example = await form_inputs(request, screen)
            result = await run_recorded(screen, inputs, example, background, off(request))
        except Blocked as exc:
            return templates.TemplateResponse(request, "partials/blocked.html", {"b": exc})
        except RunError as exc:
            return templates.TemplateResponse(request, "partials/run_error.html", {"message": str(exc)})
        return templates.TemplateResponse(request, "partials/answer.html", {
            "screen": screen, "r": result, "site": site, "chips": await screen_chips(screen, off(request)),
            "cite": lambda ref: _source_label(result, ref)})

    @app.post("/api/screens/{name}/run")
    async def api_run(name: str, body: RunRequest, background: BackgroundTasks):
        screen = screen_or_404(name)
        try:
            result = await run_recorded(screen, body.inputs, body.example, background)
        except Blocked as exc:
            return JSONResponse({"error": str(exc), "blocked": {
                "stage": exc.stage, "rules": list(exc.verdict.rules), "event_id": exc.verdict.event_id}},
                status_code=422)
        except RunError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return {
            "answer": result.answer,
            "sources": [{"n": i, "source": p.source, "heading": p.heading} for i, p in enumerate(result.sources, 1)],
            "timings": {"total_ms": result.total_ms, "model_ms": result.model_ms},
            "model": result.model_name, "tier": result.tier, "mocked": result.mocked, "tokens": result.tokens,
            "aidefense_checks": result.inspections, "aidefense_unchecked": result.unchecked,
        }

    return app


app = create_app(Settings.from_env())
