"""Load an app folder and run one screen: inputs → hooks → knowledge → prompt → AI Defense → model → answer."""
import json
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import httpx
import jinja2

from .appspec import AppSpec, load_app_spec
from .blocks import answer_problems, json_schema, placeholder_answer
from .config import AIDefense, Settings
from .hookrunner import Ctx, HookError, load_hooks, run_prepare
from .knowledge import KnowledgeIndex, Passage
from .llm import ModelError, complete_json
from .screens import ScreenError, ScreenSpec, load_screen
from .services import ServiceError, Verdict, inspect


class RunError(Exception):
    pass


class Blocked(RunError):
    """AI Defense stopped the prompt (stage "prompt") or the answer (stage "answer")."""

    def __init__(self, stage: str, verdict: Verdict, inspections: int):
        self.stage, self.verdict, self.inspections = stage, verdict, inspections
        where = "the prompt before it reached the model" if stage == "prompt" else "the answer before it reached you"
        rules = f" Rules: {', '.join(verdict.rules)}." if verdict.rules else ""
        event = f" Event ID {verdict.event_id}." if verdict.event_id else ""
        super().__init__(f"AI Defense blocked {where}.{rules}{event}")


@dataclass
class Runtime:
    settings: Settings
    spec: AppSpec
    screens: dict[str, ScreenSpec]
    indexes: dict[str, KnowledgeIndex]
    hooks: ModuleType | None
    prompts: jinja2.Environment


@dataclass
class RunResult:
    answer: dict
    sources: list[Passage]
    prompt: str
    tier: str
    model_name: str
    model_ms: int | None
    total_ms: int
    mocked: bool
    tokens: int | None = None
    inspections: int = 0
    inspect_ms: int | None = None
    unchecked: str = ""  # why AI Defense did not check this run, when it is set up but was skipped
    aidefense_failed: bool = False  # an inspection call failed during this run


def prompt_env(app_dir: Path) -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(Path(app_dir) / "prompts"),
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )


def load_runtime(settings: Settings) -> Runtime:
    """Raises AppSpecError, ScreenError or HookError with a message naming the file and the fix."""
    app_dir = Path(settings.app_dir)
    spec = load_app_spec(app_dir)
    screens, problems = {}, []
    for name in spec.screens:
        try:
            screens[name] = load_screen(app_dir, name)
        except ScreenError as exc:
            problems += exc.problems
    if problems:
        raise ScreenError(problems)
    indexes = {name: KnowledgeIndex.build(s.knowledge) for name, s in screens.items()}
    return Runtime(settings, spec, screens, indexes, load_hooks(app_dir), prompt_env(app_dir))


def _example_inputs(rt: Runtime, screen: ScreenSpec, example: int | None) -> dict[str, str]:
    if example is None:
        return {}
    if not 0 <= example < len(screen.examples):
        raise RunError(f"screen {screen.name} has no example {example}")
    values = dict(screen.examples[example].inputs)
    root = Path(rt.settings.app_dir).resolve()
    for spec in screen.inputs:
        if spec.type == "file" and values.get(spec.name):
            path = (root / values[spec.name]).resolve()
            if root not in path.parents or not path.is_file():
                raise RunError(f"example file app/{values[spec.name]} is missing")
            values[spec.name] = path.read_text(encoding="utf-8", errors="replace")
    return values


def _prompt_vars(screen: ScreenSpec, values: dict[str, str]) -> dict:
    out = {}
    for spec in screen.inputs:
        value = values.get(spec.name, "")
        if spec.type == "toggle":
            out[spec.name] = str(value).lower() in ("1", "true", "on", "yes")
        else:
            out[spec.name] = str(value)
    return out


def _render(rt: Runtime, screen: ScreenSpec, variables: dict) -> str:
    try:
        return rt.prompts.get_template(f"{screen.name}.md").render(**variables)
    except jinja2.UndefinedError as exc:
        names = ", ".join(sorted(variables))
        raise RunError(f"app/prompts/{screen.name}.md: {exc.message}; use one of {names}") from None
    except jinja2.TemplateError as exc:
        raise RunError(f"app/prompts/{screen.name}.md line {getattr(exc, 'lineno', '?')}: {exc}") from None


def _sources_block(screen: ScreenSpec, sources: list[Passage]) -> str:
    if any(b.kind == "checklist" for b in screen.answer):
        intro = "Source passages. When a step comes from one, set its source to the [n] label."
    else:
        intro = "Source passages, for context only. Answer with the fields above and no others."
    lines = ["", "", intro]
    for i, p in enumerate(sources, 1):
        title = f"{p.source} — {p.heading}" if p.heading else p.source
        lines.append(f"[{i}] {title}\n{p.text}")
    return "\n".join(lines)


async def _inspect(client: httpx.AsyncClient, aid: AIDefense, messages: list[dict], stage: str,
                   done: int) -> Verdict:
    """A verdict, or ServiceError when AI Defense cannot give one. Raises Blocked when it blocks."""
    verdict = await inspect(client, aid, messages)
    if not verdict.safe:
        raise Blocked(stage, verdict, done + 1)
    return verdict


async def run_screen(rt: Runtime, screen: ScreenSpec, inputs: dict[str, str], example: int | None,
                     client: httpx.AsyncClient, aid_client: httpx.AsyncClient | None = None,
                     skip_aidefense: str = "") -> RunResult:
    """skip_aidefense is why AI Defense, though set up, is left out of this run, such as a failed health check.
    An inspection that fails mid-run is skipped the same way, so AI Defense being down never stops a run."""
    start = time.perf_counter()
    values = _example_inputs(rt, screen, example)
    values.update({k: v for k, v in inputs.items() if v not in (None, "")})
    values = {k: v.replace("\r\n", "\n").replace("\r", "\n") if isinstance(v, str) else v
              for k, v in values.items()}
    for spec in screen.inputs:
        if not spec.optional and spec.type != "toggle" and not str(values.get(spec.name, "")).strip():
            raise RunError(f"{spec.label} is required")

    variables = _prompt_vars(screen, values)
    ctx = Ctx(app_dir=Path(rt.settings.app_dir), inputs=dict(variables), screen=screen.name,
              site=rt.spec.site or rt.settings.site_name)
    try:
        extra = run_prepare(rt.hooks, ctx)
    except HookError as exc:
        raise RunError(str(exc)) from None
    clash = set(extra) & set(variables)
    if clash:
        raise RunError(f"app/hooks.py: prepare(ctx) returned {', '.join(sorted(clash))}, which is already an input name")
    variables.update(extra)

    query = " ".join(str(v)[:1000] for v in variables.values() if isinstance(v, str))
    sources = rt.indexes[screen.name].search(query, k=4) if screen.knowledge else []
    variables.update(site=ctx.site, app_name=rt.spec.name)
    prompt = _render(rt, screen, variables) + (_sources_block(screen, sources) if sources else "")

    endpoint = rt.settings.smart if screen.model == "smart" else rt.settings.fast
    aid = rt.settings.aidefense
    inspections, inspect_ms, failed = 0, None, False
    unchecked = skip_aidefense if aid.configured and not rt.settings.mock else ""
    use_aid = aid.configured and not unchecked
    if rt.settings.mock:
        mock = screen.examples[example].mock if example is not None else None
        answer, model_ms, tokens = (mock or placeholder_answer(screen.answer)), None, None
    else:
        user = {"role": "user", "content": prompt}
        if use_aid:
            try:
                verdict = await _inspect(aid_client or client, aid, [user], "prompt", 0)
                inspections, inspect_ms = 1, verdict.ms
            except ServiceError as exc:
                unchecked, failed, use_aid = str(exc), True, False
        system = (f"You are {rt.spec.name}, an assistant running on-site at {ctx.site}. "
                  "Reply with one JSON object that matches the schema. Be short and specific.")
        messages = [{"role": "system", "content": system}, user]
        try:
            answer, model_ms, tokens = await complete_json(
                client, endpoint, rt.settings.api_key, messages, json_schema(screen.answer),
                reasoning=screen.reasoning, tier=screen.model)
        except ModelError as exc:
            raise RunError(str(exc)) from None
        if use_aid:
            reply = {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}
            try:
                verdict = await _inspect(aid_client or client, aid, [user, reply], "answer", inspections)
                inspections, inspect_ms = 2, inspect_ms + verdict.ms
            except ServiceError as exc:
                unchecked, failed = f"answer not checked: {exc}", True

    problems = answer_problems(screen.answer, answer)
    if problems:
        raise RunError("the answer did not fit the screen: " + "; ".join(problems))
    return RunResult(
        answer=answer, sources=sources, prompt=prompt, tier=screen.model,
        model_name=endpoint.model, model_ms=model_ms,
        total_ms=round((time.perf_counter() - start) * 1000), mocked=rt.settings.mock, tokens=tokens,
        inspections=inspections, inspect_ms=inspect_ms, unchecked=unchecked, aidefense_failed=failed,
    )
