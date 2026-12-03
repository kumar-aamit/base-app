import asyncio
import html as htmllib
import json
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baseapp import telemetry
from baseapp.config import Settings
from baseapp.knowledge import Passage
from baseapp.main import create_app
from baseapp.runner import RunResult
from baseapp.screens import load_screen

NETCONF = Path(__file__).resolve().parent.parent / "examples" / "netconf-guard" / "app"
AO = {"AO_OTLP_URL": "http://10.0.0.5:4318/", "LAB_USER": "team-7"}


def attrs(items) -> dict:
    return {a["key"]: next(iter(a["value"].values())) for a in items}


def result(**kw) -> RunResult:
    base = dict(answer={"verdict": "SECRET ANSWER"}, sources=[Passage("std.md", "SSH", "use ssh")],
                prompt="SECRET PROMPT running-config", tier="fast", model_name="meta-llama/Llama-3.1-8B-Instruct",
                model_ms=800, total_ms=1000, mocked=False, tokens=321)
    return RunResult(**{**base, **kw})


def test_settings_turn_ao_on_only_with_a_collector_url():
    assert not Settings.from_env({}).ao_enabled
    s = Settings.from_env(AO)
    assert s.ao_enabled and s.ao_otlp_url == "http://10.0.0.5:4318" and s.ao_stream == "team-7"
    assert Settings.from_env({**AO, "AO_AGENT_STREAM": "team-7-dev"}).ao_stream == "team-7-dev"


def test_trace_is_a_workflow_with_one_chat_span_and_carries_no_content():
    s = Settings.from_env({**AO, "APP_VERSION": "4", "APP_COMMIT": "abc1234"})
    screen = load_screen(NETCONF, "review")
    body = telemetry.answer_trace(s, "NetConf Guard", screen, result(), end_ns=2_000_000_000_000)
    assert "SECRET" not in json.dumps(body) and "running-config" not in json.dumps(body)

    rs = body["resourceSpans"][0]
    res = attrs(rs["resource"]["attributes"])
    assert res["service.name"] == "team-7" and res["lab.vm_id"] == "team-7" and res["service.version"] == "4"
    root, chat = rs["scopeSpans"][0]["spans"]
    assert root["name"] == "workflow review" and "parentSpanId" not in root
    assert chat["parentSpanId"] == root["spanId"] and chat["traceId"] == root["traceId"]
    assert len(root["traceId"]) == 32 and len(root["spanId"]) == 16

    r, c = attrs(root["attributes"]), attrs(chat["attributes"])
    assert r["gen_ai.operation.name"] == "workflow" and r["gen_ai.workflow.name"] == "review"
    assert r["app.knowledge.passages"] == "1"
    assert c["gen_ai.operation.name"] == "chat" and c["gen_ai.request.model"] == "meta-llama/Llama-3.1-8B-Instruct"
    assert c["gen_ai.usage.total_tokens"] == "321" and c["app.model.tier"] == "fast"

    assert root["endTimeUnixNano"] == chat["endTimeUnixNano"] == "2000000000000"
    assert int(root["endTimeUnixNano"]) - int(root["startTimeUnixNano"]) == 1_000_000_000
    assert int(chat["endTimeUnixNano"]) - int(chat["startTimeUnixNano"]) == 800_000_000


def test_send_posts_to_the_collector_with_the_stream_header_and_never_raises():
    seen = []

    def ok(req):
        seen.append(req)
        return httpx.Response(200, json={})

    def down(req):
        raise httpx.ConnectError("refused")

    async def go(handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await telemetry.send(c, Settings.from_env(AO), "team-7", {"resourceSpans": []})

    assert asyncio.run(go(ok)) is True
    assert str(seen[0].url) == "http://10.0.0.5:4318/v1/traces" and seen[0].headers["logstream"] == "team-7"
    assert asyncio.run(go(down)) is False
    assert asyncio.run(go(lambda req: httpx.Response(503, text="busy"))) is False


def test_a_real_run_sends_one_trace_and_mock_runs_send_none():
    mock = load_screen(NETCONF, "review").examples[0].mock
    collector = []

    def handler(req):
        if req.url.path == "/v1/traces":
            collector.append(req)
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(mock)}}],
                                          "usage": {"total_tokens": 99}})

    settings = Settings.from_env({"APP_DIR": str(NETCONF), "LLM_FAST_URL": "http://fast/v1",
                                  "LLM_FAST_MODEL": "meta-llama/Llama-3.1-8B-Instruct", **AO})
    app = create_app(settings)
    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(app) as c:
        assert c.post("/api/screens/review/run", json={"example": 0}).status_code == 200
        deadline = time.monotonic() + 2
        while not collector and time.monotonic() < deadline:
            time.sleep(0.01)
    assert len(collector) == 1 and collector[0].headers["logstream"] == "team-7"
    spans = json.loads(collector[0].content)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert attrs(spans[1]["attributes"])["gen_ai.usage.total_tokens"] == "99"

    mocked = create_app(Settings.from_env({"APP_DIR": str(NETCONF), "LLM_MOCK": "1", **AO}))
    mocked.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(mocked) as c:
        assert c.post("/api/screens/review/run", json={"example": 0}).status_code == 200
    assert len(collector) == 1


def test_air_gap_tile_and_chip_say_metadata_goes_out_when_ao_is_on():
    def page(path, **env):
        app = create_app(Settings.from_env({"APP_DIR": str(NETCONF), "LLM_MOCK": "1", **env}))
        return htmllib.unescape(TestClient(app).get(path).text)

    assert "0 external calls · AO on" in page("/status", **AO) and "Metadata out" in page("/s/review", **AO)
    assert "What you type and the answer stay on-site." in page("/status", **AO)
    assert "AO on" not in page("/status") and "Metadata out" not in page("/s/review")
