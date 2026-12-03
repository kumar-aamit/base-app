"""One GenAI trace per answer, sent as OTLP/HTTP JSON to the cluster's Splunk OTel Collector. No SDK.

The collector forwards it to Splunk Agent Observability; the `logstream` header names the team's agent
stream. Only metadata leaves the pod: screen, model, timings, token count, version. Never the prompt,
the inputs or the answer.
"""
import logging
import secrets
import time

import httpx

from . import __version__
from .config import Settings
from .runner import RunResult
from .screens import ScreenSpec

log = logging.getLogger("baseapp.telemetry")
TIMEOUT_S = 2.0
_last_error = ""


def _attr(key: str, value) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _attrs(values: dict) -> list[dict]:
    return [_attr(k, v) for k, v in values.items() if v is not None and v != ""]


def stream_name(settings: Settings, app_name: str) -> str:
    return settings.ao_stream or app_name


def answer_trace(settings: Settings, app_name: str, screen: ScreenSpec, result: RunResult,
                 end_ns: int | None = None) -> dict:
    """The OTLP JSON body for one answer: a workflow span for the screen with one chat span under it."""
    end_ns = end_ns or time.time_ns()
    start_ns = end_ns - result.total_ms * 1_000_000
    model_ns = (result.model_ms or 0) * 1_000_000
    trace_id, root_id, chat_id = secrets.token_hex(16), secrets.token_hex(8), secrets.token_hex(8)
    stream = stream_name(settings, app_name)
    root = {
        "traceId": trace_id, "spanId": root_id, "name": f"workflow {screen.name}", "kind": 1,
        "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(end_ns), "status": {"code": 1},
        "attributes": _attrs({
            "gen_ai.operation.name": "workflow",
            "gen_ai.workflow.name": screen.name,
            "app.name": app_name,
            "app.screen.title": screen.title,
            "app.knowledge.passages": len(result.sources),
        }),
    }
    chat = {
        "traceId": trace_id, "spanId": chat_id, "parentSpanId": root_id, "name": f"chat {result.model_name}",
        "kind": 3, "startTimeUnixNano": str(end_ns - model_ns), "endTimeUnixNano": str(end_ns),
        "status": {"code": 1},
        "attributes": _attrs({
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": "openai",
            "gen_ai.request.model": result.model_name,
            "gen_ai.response.model": result.model_name,
            "gen_ai.usage.total_tokens": result.tokens,
            "app.model.tier": result.tier,
        }),
    }
    resource = _attrs({
        "service.name": stream,
        "service.version": settings.version,
        "lab.vm_id": stream,
        "deployment.environment": settings.site_name,
        "app.commit": settings.commit,
    })
    return {"resourceSpans": [{
        "resource": {"attributes": resource},
        "scopeSpans": [{"scope": {"name": "baseapp", "version": __version__}, "spans": [root, chat]}],
    }]}


async def send(client: httpx.AsyncClient, settings: Settings, stream: str, body: dict) -> bool:
    """POST one trace; never raises. Warns once per distinct failure so a missing collector is visible
    in the pod log without repeating on every answer."""
    global _last_error
    try:
        response = await client.post(f"{settings.ao_otlp_url}/v1/traces", json=body,
                                     headers={"logstream": stream}, timeout=TIMEOUT_S)
        error = "" if response.status_code < 300 else f"HTTP {response.status_code}: {response.text[:200]}"
    except httpx.HTTPError as exc:
        error = f"{type(exc).__name__}: {exc}"
    if error and error != _last_error:
        log.warning("agent observability: trace not sent to %s (%s)", settings.ao_otlp_url, error)
    elif not error and _last_error:
        log.info("agent observability: traces reach %s again", settings.ao_otlp_url)
    _last_error = error
    return not error
