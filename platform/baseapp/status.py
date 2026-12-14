"""System status: the tiles on the status page, the chips above each screen, and in-process counters.

Every number here is measured in this pod or read from its settings. Counters live in memory and
start again at zero when a new build rolls out; the pod stays stateless.
"""
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import partial

from .config import ModelEndpoint, Settings
from .health import CheckResult
from .knowledge import KnowledgeIndex
from .screens import ScreenSpec, StatusChip
from .services import Endpoint

DEFAULT_CHIPS = ("airgap", "stored", "runs", "last", "model")
CHIP_LABELS = {"airgap": "Air-gapped", "stored": "Data stored", "runs": "Runs", "last": "Last answer",
               "model": "Model", "knowledge": "Knowledge"}

ASKS = {
    "fast": {
        "title": "Ask the fast model",
        "question": "%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: admin] [Source: 10.1.4.22]",
        "prompt": "Classify this network log line in two short sentences: what happened, how severe, "
                  "and what to watch for next.\n\n%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: admin] "
                  "[Source: 10.1.4.22]",
        "mock": "Failed login, medium severity: the admin account was tried from 10.1.4.22. Repeated "
                "failures from the same source would suggest a password spray.",
    },
    "smart": {
        "title": "Ask the smart model",
        "question": "In two sentences, why should a hospital run AI on-site?",
        "prompt": "In two sentences, why should a hospital run AI on-site rather than in a public cloud?",
        "mock": "A hospital handles protected health information in almost every record, so keeping the "
                "model on-site removes any question of who else can see that data. It also keeps clinical "
                "tools working during an internet outage and avoids a per-token bill for high-volume work.",
    },
}
LOAD_REQUESTS = 10
# Tiles whose good news only a model call can back up. Mock mode calls no model, so they show grey.
MOCK_METRICS = {"airgap": "nothing called", "private": "nothing sent", "region": "nothing sent",
                "tokens": "no tokens used", "load": "no GPUs used"}
LOAD_PROMPT = "Reply with one word: the severity (low, medium or high) of 'interface Gi1/0/3 changed state to down'."


@dataclass
class Stats:
    started: float = field(default_factory=time.time)
    tokens: int = 0
    runs: dict[str, int] = field(default_factory=dict)
    last_ms: dict[str, int] = field(default_factory=dict)
    load_ms: list[int] = field(default_factory=list)
    inspected: int = 0
    blocked: int = 0
    unchecked: int = 0
    events_sent: int = 0
    events_failed: int = 0
    events_skipped: int = 0

    def record_run(self, screen: str, total_ms: int, tokens: int | None) -> None:
        self.runs[screen] = self.runs.get(screen, 0) + 1
        self.last_ms[screen] = total_ms
        self.tokens += tokens or 0

    def record_inspections(self, n: int, *, blocked: bool = False, unchecked: bool = False) -> None:
        self.inspected += n
        self.blocked += int(blocked)
        self.unchecked += int(unchecked)

    def record_event(self, outcome: str) -> None:
        """outcome is sent, failed or skipped (Splunk was unhealthy, so no send was tried)."""
        setattr(self, f"events_{outcome}", getattr(self, f"events_{outcome}") + 1)

    @property
    def load_median(self) -> int | None:
        return round(statistics.median(self.load_ms)) if self.load_ms else None

    @property
    def deployed(self) -> str:
        return datetime.fromtimestamp(self.started, timezone.utc).strftime("%b %-d, %H:%M UTC")


def memory_mib() -> float | None:
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def model_label(endpoint: ModelEndpoint) -> str:
    if not endpoint.model:
        return "not configured"
    return f"{endpoint.short_name} · {endpoint.precision}" if endpoint.precision else endpoint.short_name


def seconds(ms: int | None) -> str:
    if ms is None:
        return "—"
    return f"{ms} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


TILE_GROUPS = (
    ("app", "App", ("app", "knowledge")),
    ("models", "Models", ("fast", "smart", "models")),
    ("security", "Security", ("aidefense", "airgap", "private", "region")),
    ("observability", "Observability", ("splunk", "tokens", "load")),
)


@dataclass(frozen=True)
class Tile:
    id: str
    name: str
    icon: str
    status: str
    metric: str
    meaning: str
    state: str = "ok"  # ok, fail or skip
    logo: str = ""  # a product logo in static/vendor/logos/, shown instead of the icon
    switch: str = ""  # on or off when the tile has a switch, else empty


OFF_COOKIE = "baseapp_off"
SWITCHABLE = ("aidefense", "splunk")
SWITCH_NAMES = {"aidefense": "AI Defense", "splunk": "Splunk"}
OFF_REASON = "switched off on System status"
SWITCH_NOTE = " The switch turns it off for your own screen runs in this browser."


def switched_off(cookie: str | None) -> frozenset[str]:
    """The services this browser has switched off, from the OFF_COOKIE value: names joined by dots, since a
    comma would make the cookie quoted."""
    return frozenset(name.strip() for name in (cookie or "").split(".")) & frozenset(SWITCHABLE)


def model_logo(endpoint: ModelEndpoint) -> str:
    return "nvidia" if endpoint.model.lower().startswith("nvidia/") else ""


def _model_tile(tid: str, name: str, icon: str, check: CheckResult | None, endpoint: ModelEndpoint,
                meaning: str) -> Tile:
    tile = partial(Tile, tid, name, icon, meaning=meaning, logo=model_logo(endpoint))
    if check is None:
        return tile("Checking", model_label(endpoint), state="skip")
    if check.ok is None:
        return tile("Mock mode", model_label(endpoint), state="skip")
    if not check.ok:
        return tile("Down", check.detail, state="fail")
    return tile("Ready", f"{check.ms} ms · {model_label(endpoint)}")


def _aidefense_tile(settings: Settings, site: str, stats: Stats, check: CheckResult | None, off: bool) -> Tile:
    meaning = (f"Cisco AI Defense, on-site in {site}, checks prompts before they reach the model and "
               "answers before they reach you, against the policies your security team sets. Every app on this "
               "platform gets it with no code. It is used while its health check passes; when it cannot be "
               "reached, runs go on without it and each answer says it was not checked.")
    tile = partial(Tile, "aidefense", "AI Defense", "shield-check", meaning=meaning, logo="cisco")
    if not settings.aidefense.configured:
        return tile("Not connected", "not set up", state="skip")
    if settings.mock:
        return tile("Mock mode", "not called", state="skip")
    tile = partial(tile, meaning=meaning + SWITCH_NOTE, switch="on")
    if off:
        return tile("Off", "switched off in this browser", state="skip", switch="off")
    if check is None:
        return tile("Checking", "health check", state="skip")
    unchecked = f" · {stats.unchecked:,} unchecked" if stats.unchecked else ""
    if not check.ok:
        return tile("Bypassed", f"{check.detail}\nruns go unchecked{unchecked}", state="fail")
    if not stats.inspected and not stats.unchecked:
        return tile("Waiting", "checks the next run", state="skip")
    return tile("Inspecting", f"{stats.inspected:,} checked · {stats.blocked:,} blocked{unchecked}")


def _splunk_tile(settings: Settings, site: str, stats: Stats, check: CheckResult | None, off: bool) -> Tile:
    meaning = (f"Runs are sent to Splunk in {site}, one event each: app, screen, model, timings, tokens and "
               "AI Defense verdicts. What you type and the answers are never sent, so every app can be "
               "watched in one place without moving the data. Events are sent while its health check passes "
               "and skipped while it fails; runs are never held up.")
    tile = partial(Tile, "splunk", "Splunk", "activity", meaning=meaning, logo="splunk")
    if not settings.splunk.configured:
        return tile("Not connected", "not set up", state="skip")
    if settings.mock:
        return tile("Mock mode", "not called", state="skip")
    tile = partial(tile, meaning=meaning + SWITCH_NOTE, switch="on")
    if off:
        return tile("Off", "switched off in this browser", state="skip", switch="off")
    lost = stats.events_failed + stats.events_skipped
    dropped = f" · {lost:,} not sent" if lost else ""
    if check is None:
        return tile("Checking", f"{plural(stats.events_sent, 'event')} sent{dropped}", state="skip")
    if not check.ok:
        return tile("Not sending", f"{check.detail}{dropped}", state="fail")
    return tile("Streaming", f"{plural(stats.events_sent, 'event')} sent{dropped}")


def _outside(endpoints: Sequence[Endpoint], inputs_only: bool = False) -> list[Endpoint]:
    """Endpoints not shown to be on-site, one per host."""
    out: dict[str, Endpoint] = {}
    for e in endpoints:
        if not e.onsite and (e.gets_input or not inputs_only):
            out.setdefault(e.host, e)
    return list(out.values())


def _hosts(endpoints: list[Endpoint]) -> str:
    return "\n".join(f"{e.host}: {e.why}" for e in endpoints)


def _airgap_tile(endpoints: Sequence[Endpoint]) -> Tile:
    meaning = ("Nothing in your app reaches the internet. Scripts, styles, fonts, the models and platform "
               "services are all on-site, so it keeps working offline. Every address the app calls is checked: "
               "a cluster name, a private address, or a domain set as on-site. The agentic harness you build "
               "with is separate: its tool calls, such as MCP servers, go out through AI Defense.")
    tile = partial(Tile, "airgap", "App air-gapped", "wifi-off", meaning=meaning)
    outside = _outside(endpoints)
    if outside:
        return tile("Not confirmed", _hosts(outside), state="fail")
    hosts = len({e.host for e in endpoints})
    return tile("On", f"0 external calls · {plural(hosts, 'endpoint')} on-site" if hosts else "0 external calls")


def _private_tile(settings: Settings, site: str, endpoints: Sequence[Endpoint]) -> Tile:
    meaning = (f"What you type goes only to the models in {site}"
               f"{' and AI Defense' if settings.aidefense.configured else ''} and is never written to disk or "
               f"logs.{' Splunk gets only timings, counts and verdicts.' if settings.splunk.configured else ''}")
    outside = _outside(endpoints, inputs_only=True)
    if outside:
        return Tile("private", "Private data", "lock", "Not confirmed", _hosts(outside), meaning, "fail")
    return Tile("private", "Private data", "lock", "On-site", "0 bytes stored", meaning)


def _region_tile(settings: Settings, site: str, endpoints: Sequence[Endpoint]) -> Tile:
    meaning = (f"Every hop, from your browser to the app{' to AI Defense' if settings.aidefense.configured else ''}"
               f" to the model, is inside {site}, so regulated data stays in-region and you can show where it went.")
    outside = _outside(endpoints, inputs_only=True)
    if outside:
        return Tile("region", "Data residency", "landmark", "Not confirmed", _hosts(outside), meaning, "fail")
    return Tile("region", "Data residency", "landmark", "In-region",
                f"{4 if settings.aidefense.configured else 3} hops on-site", meaning)


def pinned_metric(settings: Settings) -> str:
    """The Model version tile's metric. The model names are already on the Fast and Smart tiles."""
    set_ = [f"{tier} {ep.precision}" for tier, ep in (("smart", settings.smart), ("fast", settings.fast))
            if ep.model and ep.precision]
    return " · ".join(set_) if set_ else "fixed until you change them"


def all_nvidia(settings: Settings) -> bool:
    """True when at least one model is set and every set model ID starts with nvidia/."""
    models = [ep.model for ep in (settings.fast, settings.smart) if ep.model]
    return bool(models) and all(m.lower().startswith("nvidia/") for m in models)


def intro(settings: Settings, site: str) -> str:
    """The line under the status page heading. AI Defense and Splunk are skipped while unhealthy and
    mock mode calls no model, so it claims nothing a tile could contradict."""
    lead = "Describe what you need and the agentic harness builds the app. "
    if settings.mock:
        return lead + f"It runs in {site}; mock mode is on, so no model is called."
    vendor = "NVIDIA models" if all_nvidia(settings) else "the lab's own models"
    added = [text for on, text in ((settings.aidefense.configured, "Cisco AI Defense checking prompts and answers"),
                                   (settings.splunk.configured, "Splunk recording run timings")) if on]
    return (lead + f"It runs in {site} on {vendor} and dedicated GPUs"
            + (f", with {' and '.join(added)}" if added else "") + ".")


def tiles(settings: Settings, site: str, stats: Stats, indexes: dict[str, KnowledgeIndex],
          checks: dict[str, CheckResult] | None = None, endpoints: Sequence[Endpoint] = (),
          off: frozenset[str] = frozenset()) -> list[Tile]:
    checks = checks or {}
    mem = memory_mib()
    passages = sum(len(ix.passages) for ix in indexes.values())
    probe = time.perf_counter()
    for ix in indexes.values():
        ix.search("password telnet snmp ssh", k=4)
    search_ms = (time.perf_counter() - probe) * 1000
    fast, smart = settings.fast, settings.smart
    out = [
        Tile("app", "App", "server", "Ready",
             f"v{settings.version} · {settings.commit[:7]}" + (f" · {mem:.0f} MiB" if mem else ""),
             "Your app runs as a small container on the Kubernetes cluster. Every push rebuilds it and "
             "rolls it out; the version goes up by one each time."),
        _model_tile("fast", "Fast model", "zap", checks.get("Fast model"), fast,
                    f"{fast.model or 'The fast tier'} on {site} GPUs. Answers short, simple tasks almost "
                    "instantly."),
        _model_tile("smart", "Smart model", "cpu", checks.get("Smart model"), smart,
                    f"{smart.model or 'The smart tier'} on {site} GPUs. Handles reasoning-heavy work such as "
                    "reviewing a config or triaging an alert."),
        Tile("knowledge", "Knowledge", "search", "Ready" if passages else "None yet",
             f"{plural(passages, 'section')} · {search_ms:.0f} ms" if passages else "no documents yet",
             "Searches the documents in your app, such as a standard or a runbook, and gives the model the "
             "relevant sections. It runs inside the app.", "ok" if passages else "skip"),
        _aidefense_tile(settings, site, stats, checks.get("AI Defense"), "aidefense" in off),
        _splunk_tile(settings, site, stats, checks.get("Splunk"), "splunk" in off),
        _airgap_tile(endpoints),
        _private_tile(settings, site, endpoints),
        Tile("tokens", "Token cost", "coins", "$0", f"{stats.tokens:,} tokens",
             "On-site models have no per-token bill. The count is every token this build has used since it "
             "started."),
        _region_tile(settings, site, endpoints),
        Tile("load", "Under load", "gauge", "Ready",
             f"10 at once · median {stats.load_median} ms" if stats.load_median else "dedicated GPUs",
             f"These GPUs are not shared with other tenants, so answers stay fast when everyone asks at "
             f"once. The test below sends {LOAD_REQUESTS} requests at once to the fast model."),
        Tile("models", "Model version", "sliders-horizontal", "Pinned", pinned_metric(settings),
             f"Smart tier: {smart.model or 'not configured'}"
             f"{' at ' + smart.precision if smart.precision else ''}. Fast tier: {fast.model or 'not configured'}"
             f"{' at ' + fast.precision if fast.precision else ''}. You choose the models, their precision "
             "and when they change, so answers stay consistent."),
    ]
    if settings.mock:
        out = [replace(t, status="Mock mode", metric=MOCK_METRICS[t.id], state="skip") if t.id in MOCK_METRICS else t
               for t in out]
    return out


@dataclass(frozen=True)
class Summary:
    state: str  # ok, fail or skip
    title: str
    detail: str
    checked: str


def summary(all_tiles: list[Tile], mock: bool) -> Summary:
    """One line above the tiles: whether anything needs attention, and when it was checked."""
    checked = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    failing = [t.name for t in all_tiles if t.state == "fail"]
    if failing:
        verb = "needs" if len(failing) == 1 else "need"
        return Summary("fail", f"{len(failing)} {verb} attention", ", ".join(failing), checked)
    if any(t.status == "Checking" for t in all_tiles):
        return Summary("skip", "Checking…", "", checked)
    if mock:
        return Summary("skip", "Mock mode", "The app is running without models, for rehearsals.", checked)
    idle = [t.name for t in all_tiles if t.status == "Not connected"]
    switched = [t.name for t in all_tiles if t.status == "Off"]
    detail = ("App and both models are answering." + (f" Not connected: {', '.join(idle)}." if idle else "")
              + (f" Switched off: {', '.join(switched)}." if switched else ""))
    return Summary("ok", "Ready to build", detail, checked)


@dataclass(frozen=True)
class Hop:
    name: str
    detail: str
    state: str  # ok, fail or skip


@dataclass(frozen=True)
class Route:
    hops: list[Hop]
    note: str
    state: str


def route(all_tiles: list[Tile], site: str, mock: bool, nvidia: bool) -> Route:
    """The path a run takes, from the browser to Splunk, each hop colored by its tile's live state.
    The browser is on the user's own machine, so the note only speaks for the hops after it."""
    by_id = {t.id: t for t in all_tiles}

    def worst(*ids: str) -> str:
        states = [by_id[i].state for i in ids if i in by_id]
        return "fail" if "fail" in states else "skip" if "skip" in states else "ok"

    hops = [
        Hop("Your browser", "what you type", "ok"),
        Hop("Your app", "container on Kubernetes", worst("app")),
        Hop("AI Defense", by_id["aidefense"].status.lower() if "aidefense" in by_id else "", worst("aidefense")),
        Hop("NVIDIA models" if nvidia else "Models", "fast and smart, on GPUs", worst("fast", "smart")),
        Hop("Splunk", "off" if "splunk" in by_id and by_id["splunk"].status == "Off" else "timings and counts only",
            worst("splunk")),
    ]
    if mock:
        return Route(hops, "Mock mode: no hop after your app is called.", "skip")
    if worst("airgap", "private", "region") == "fail":
        return Route(hops, f"Not every hop after your browser is shown to be inside {site}. See Security.", "fail")
    inside = f"Every hop after your browser is inside {site}."
    failing = [h.name for h in hops if h.state == "fail"]
    if failing:
        return Route(hops, f"{inside} Needs attention: {', '.join(failing)}.", "fail")
    return Route(hops, inside, "ok")


def tile_groups(all_tiles: list[Tile]) -> list[tuple[str, str, list[Tile]]]:
    """The tiles in their status page sections: (id, title, tiles), in TILE_GROUPS order."""
    by_id = {t.id: t for t in all_tiles}
    return [(gid, title, [by_id[i] for i in ids if i in by_id]) for gid, title, ids in TILE_GROUPS]


@dataclass(frozen=True)
class Chip:
    kind: str
    label: str
    value: str
    meaning: str
    state: str = "ok"


def chips(screen: ScreenSpec, settings: Settings, site: str, stats: Stats,
          index: KnowledgeIndex | None, endpoints: Sequence[Endpoint] = (),
          off: frozenset[str] = frozenset()) -> list[Chip]:
    outside = _outside(endpoints)
    chosen = screen.status if screen.status is not None else tuple(
        StatusChip(k) for k in DEFAULT_CHIPS + (("knowledge",) if screen.knowledge else ()))
    endpoint = settings.smart if screen.model == "smart" else settings.fast
    runs = stats.runs.get(screen.name, 0)
    docs = len({p.source for p in index.passages}) if index else 0
    sections = len(index.passages) if index else 0
    out = []
    for c in chosen:
        label = c.label or CHIP_LABELS[c.kind]
        value, meaning = {
            "airgap": ("Not confirmed" if outside else "On",
                       f"Not shown to be on-site: {', '.join(e.host for e in outside)}. See System status."
                       if outside else "Nothing in this app reaches the internet. Scripts, styles and the model "
                                       "are all on-site, so it keeps working offline."),
            "stored": ("None", f"What you enter goes only to the {screen.model} model in {site} for this "
                               "answer. It is never written to disk or logs."),
            "runs": (f"{runs} · $0", f"Answers since this build started, and what they cost. On-site models "
                                     f"have no per-token bill: {stats.tokens:,} tokens so far."),
            "last": (seconds(stats.last_ms.get(screen.name)),
                     "Time from pressing Run to the full answer, on dedicated on-site GPUs."),
            "model": (model_label(endpoint),
                      f"{endpoint.model or 'Not configured'}"
                      f"{' at ' + endpoint.precision if endpoint.precision else ''}, the {screen.model} tier. "
                      "It only changes when you change it, so answers stay consistent."),
            "knowledge": (f"{plural(docs, 'doc')} · {plural(sections, 'section')}",
                          "Every answer is checked against the documents in this app, and steps cite the "
                          "section they came from."),
        }[c.kind]
        out.append(Chip(c.kind, label, value, meaning, "fail" if c.kind == "airgap" and outside else "ok"))
    if "aidefense" in off and settings.aidefense.configured and not settings.mock:
        out.append(Chip("aidefense", "AI Defense", "Off", "AI Defense is switched off on System status, so your "
                                                          "runs are not checked. Switch it on there.", "skip"))
    return out
