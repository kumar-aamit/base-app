import asyncio
import html as htmllib
import json
import re
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baseapp.config import Settings
from baseapp.main import create_app
from baseapp.screens import load_screen

ROOT = Path(__file__).resolve().parent.parent
NETCONF = ROOT / "examples" / "netconf-guard" / "app"
MOCK = load_screen(NETCONF, "review").examples[0].mock
ANSWER = json.dumps(MOCK)
LABEL = MOCK["risk"]["label"]
MODELS = {"LLM_FAST_URL": "http://fast/v1", "LLM_FAST_MODEL": "meta-llama/Llama-3.1-8B-Instruct",
          "LLM_SMART_URL": "http://smart/v1", "LLM_SMART_MODEL": "nvidia/nemotron-3.5-super"}
AID = {"AIDEFENSE_URL": "https://aid.lab", "AIDEFENSE_API_KEY": "aid-key"}
SPLUNK = {"SPLUNK_HEC_URL": "https://splunk.lab:8088", "SPLUNK_HEC_TOKEN": "hec-token", "SPLUNK_INDEX": "lab"}
SAFE = {"is_safe": True, "classifications": [], "rules": [], "event_id": "ev-ok"}
UNSAFE = {"is_safe": False, "classifications": ["PRIVACY_VIOLATION"], "event_id": "ev-42",
          "rules": [{"rule_name": "PII", "classification": "PRIVACY_VIOLATION"}]}


def text(r) -> str:
    return htmllib.unescape(r.text)


class Lab:
    """Fake on-site services: models, AI Defense and Splunk, each answering what the test sets."""

    def __init__(self, inspect=(SAFE,), aid_health=200, splunk_health=200, splunk_event=200):
        self.inspect, self.aid_health = list(inspect), aid_health
        self.splunk_health, self.splunk_event = splunk_health, splunk_event
        self.calls: list[tuple[str, httpx.Request]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host = req.url.host
        self.calls.append((host, req))
        if host == "aid.lab" and req.method == "GET":
            return httpx.Response(self.aid_health)
        if host == "aid.lab":
            reply = self.inspect.pop(0) if len(self.inspect) > 1 else self.inspect[0]
            return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)
        if host == "splunk.lab":
            if req.url.path.endswith("/health"):
                return httpx.Response(self.splunk_health, json={"text": "HEC is healthy"})
            return httpx.Response(self.splunk_event, json={"text": "Success", "code": 0})
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": MODELS["LLM_FAST_MODEL"]},
                                                      {"id": MODELS["LLM_SMART_MODEL"]}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}}], "usage": {"total_tokens": 99}})

    def to(self, host: str) -> list[httpx.Request]:
        return [r for h, r in self.calls if h == host]

    def inspections(self) -> list[httpx.Request]:
        return [r for r in self.to("aid.lab") if r.method == "POST"]


def make(lab: Lab, app_dir=NETCONF, resolver=None, **env):
    app = create_app(Settings.from_env({"APP_DIR": str(app_dir), "SITE_NAME": "dCloud lab",
                                        "ONSITE_DOMAINS": "lab", **MODELS, **env}))
    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(lab))
    app.state.resolver = resolver
    return app, TestClient(app)


def tile(page: str, name: str) -> str:
    return page.split(f'<span class="tile-name">{name}</span>')[1].split('<div class="tile ')[0]


def test_settings_read_both_services_from_the_environment():
    s = Settings.from_env({**AID, **SPLUNK, "SPLUNK_INSECURE_TLS": "1"})
    assert s.aidefense.configured and s.aidefense.inspect_url == "https://aid.lab/api/v1/inspect/chat"
    assert s.aidefense.verify_tls and not s.splunk.verify_tls and s.splunk.index == "lab"
    full = Settings.from_env({"AIDEFENSE_URL": "https://aid.lab/api/v1/inspect/chat/", "AIDEFENSE_API_KEY": "k"})
    assert full.aidefense.inspect_url == "https://aid.lab/api/v1/inspect/chat"
    blank = Settings.from_env({})
    assert not blank.aidefense.configured and not blank.splunk.configured


def test_tiles_say_not_connected_until_the_services_are_set_up(tmp_path):
    page = text(TestClient(create_app(Settings.from_env({"APP_DIR": str(tmp_path), "LLM_MOCK": "1"}))).get("/status"))
    for name in ("AI Defense", "Splunk"):
        assert "dot-skip" in tile(page, name) and "Not connected" in tile(page, name)
    assert "Mock mode" in tile(page, "Data residency")
    app, c = make(Lab())
    assert "3 hops on-site" in tile(text(c.get("/status")), "Data residency")


def test_product_tiles_show_their_logo_and_models_show_nvidia_only_for_nvidia_models(tmp_path):
    def logos(**env):
        app = create_app(Settings.from_env({"APP_DIR": str(tmp_path), "LLM_MOCK": "1", **env}))
        page = TestClient(app).get("/status").text
        return dict(re.findall(r'<span class="tile-logo logo-(\w+)">.*?</span>\s*<span class="tile-name">([^<]+)',
                               page, flags=re.S))
    assert logos() == {"cisco": "AI Defense", "splunk": "Splunk"}
    both = logos(LLM_FAST_MODEL="nvidia/llama-3.1-nemotron-nano-8b-v1", LLM_SMART_MODEL="nvidia/nemotron-3.5-super")
    assert set(both) == {"cisco", "splunk", "nvidia"}
    other = logos(LLM_FAST_MODEL="meta-llama/Llama-3.1-8B-Instruct")
    assert "nvidia" not in other


def test_logos_are_decorative_and_carry_no_title():
    from baseapp.main import logo
    svg = str(logo("cisco"))
    assert 'aria-hidden="true"' in svg and 'fill="currentColor"' in svg and "<title>" not in svg


def test_mock_mode_calls_neither_service(tmp_path):
    lab = Lab()
    app, c = make(lab, LLM_MOCK="1", **AID, **SPLUNK)
    c.post("/s/review/run", data={"example": "0"})
    page = text(c.get("/status/tiles"))
    assert lab.calls == []
    assert "Mock mode" in tile(page, "AI Defense") and "Mock mode" in tile(page, "Splunk")


def test_ai_defense_checks_the_prompt_before_the_model_and_the_answer_after():
    lab = Lab()
    app, c = make(lab, **AID)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    order = [(h, r.method) for h, r in lab.calls]
    assert order == [("aid.lab", "GET"), ("aid.lab", "POST"), ("fast", "POST"), ("aid.lab", "POST")]
    first, second = (json.loads(r.content) for r in lab.inspections())
    assert [m["role"] for m in first["messages"]] == ["user"]
    assert [m["role"] for m in second["messages"]] == ["user", "assistant"]
    assert lab.inspections()[0].headers["x-cisco-ai-defense-api-key"] == "aid-key"
    assert "Not checked by AI Defense" not in frag
    assert "AI Defense</span>" in frag and "checked" in frag
    assert "It goes only to AI Defense and the fast model server on-site." in text(c.get("/s/review"))
    page = text(c.get("/status"))
    assert "Inspecting" in tile(page, "AI Defense") and "2 checked · 0 blocked" in tile(page, "AI Defense")
    assert "4 hops on-site" in page


def test_a_blocked_prompt_never_reaches_the_model():
    lab = Lab(inspect=(UNSAFE,))
    app, c = make(lab, **AID)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert lab.to("fast") == []
    assert "Blocked by AI Defense." in frag and "before it reached the model" in frag
    assert '<span class="sev sev-high">PII</span>' in frag and "Event ID ev-42" in frag
    api = c.post("/api/screens/review/run", json={"example": 0})
    assert api.status_code == 422
    assert api.json()["blocked"] == {"stage": "prompt", "rules": ["PII"], "event_id": "ev-42"}
    assert "2 checked · 2 blocked" in tile(text(c.get("/status")), "AI Defense")
    assert app.state.stats.runs == {}


def test_a_blocked_answer_is_not_shown():
    lab = Lab(inspect=(SAFE, UNSAFE))
    app, c = make(lab, **AID)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert len(lab.to("fast")) == 1
    assert "The answer was stopped before it reached you." in frag and LABEL not in frag


def test_a_failed_health_check_leaves_ai_defense_out_and_says_so():
    lab = Lab(aid_health=503)
    app, c = make(lab, **AID, **SPLUNK)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert lab.inspections() == [] and len(lab.to("fast")) == 1
    assert "Not checked by AI Defense: health check failed (HTTP 503)" in frag and LABEL in frag
    assert "AI Defense</span>" not in frag
    page = text(c.get("/status/tiles"))
    t = tile(page, "AI Defense")
    assert "dot-fail" in t and "Bypassed" in t and "HTTP 503" in t and "runs go unchecked · 1 unchecked" in t
    assert summary_line(page).startswith("1 needs attention AI Defense")
    e = json.loads([r for r in lab.to("splunk.lab") if r.url.path.endswith("/event")][-1].content)["event"]
    assert e["outcome"] == "answered" and e["aidefense"] == {"skipped": "health check failed (HTTP 503)"}
    api = c.post("/api/screens/review/run", json={"example": 0}).json()
    assert api["aidefense_checks"] == 0 and api["aidefense_unchecked"] == "health check failed (HTTP 503)"


def test_an_inspection_that_fails_mid_run_lets_the_run_finish_and_bypasses_ai_defense():
    lab = Lab(inspect=(httpx.Response(503),))
    app, c = make(lab, **AID)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert len(lab.inspections()) == 1 and len(lab.to("fast")) == 1
    assert "Not checked by AI Defense: AI Defense returned HTTP 503" in frag
    c.post("/s/review/run", data={"example": "0"})
    assert len(lab.inspections()) == 1 and len(lab.to("fast")) == 2
    t = tile(text(c.get("/status/tiles")), "AI Defense")
    assert "Bypassed" in t and "AI Defense returned HTTP 503" in t and "2 unchecked" in t


def test_ai_defense_comes_back_once_its_health_check_passes_again():
    lab = Lab(aid_health=503)
    app, c = make(lab, **AID)
    app.state.health_ttl = 0
    c.post("/s/review/run", data={"example": "0"})
    assert lab.inspections() == []
    lab.aid_health = 200
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert len(lab.inspections()) == 2 and "Not checked by AI Defense" not in frag
    assert "Inspecting" in tile(text(c.get("/status/tiles")), "AI Defense")


def test_health_results_are_reused_for_thirty_seconds():
    lab = Lab()
    app, c = make(lab, **AID)
    for _ in range(3):
        c.post("/s/review/run", data={"example": "0"})
    c.get("/status/tiles")
    assert [r.method for r in lab.to("aid.lab")].count("GET") == 1


def test_splunk_gets_one_event_per_run_without_what_anyone_typed():
    lab = Lab()
    app, c = make(lab, **AID, **SPLUNK, LAB_USER="user-7", APP_VERSION="4")
    secret = "hostname SECRET-CORE-SW\nenable password cisco123"
    r = c.post("/api/screens/review/run", json={"inputs": {"config": secret, "platform": "Cisco IOS XE switch"}})
    assert r.status_code == 200 and r.json()["aidefense_checks"] == 2
    sent = [r for r in lab.to("splunk.lab") if r.url.path == "/services/collector/event"]
    assert len(sent) == 1 and sent[0].headers["authorization"] == "Splunk hec-token"
    body = json.loads(sent[0].content)
    assert body["index"] == "lab" and body["sourcetype"] == "base-app:run"
    e = body["event"]
    assert e["outcome"] == "answered" and e["screen"] == "review" and e["tier"] == "fast"
    assert e["tokens"] == 99 and e["aidefense_checks"] == 2 and e["lab_user"] == "user-7" and e["version"] == "4"
    assert "SECRET" not in sent[0].content.decode() and "cisco123" not in sent[0].content.decode()
    assert ANSWER[:40] not in sent[0].content.decode()


def test_splunk_records_blocks_with_their_rules():
    lab = Lab(inspect=(UNSAFE,))
    app, c = make(lab, **AID, **SPLUNK)
    c.post("/s/review/run", data={"example": "0"})
    e = json.loads(lab.to("splunk.lab")[-1].content)["event"]
    assert e["outcome"] == "blocked"
    assert e["aidefense"] == {"blocked_at": "prompt", "rules": ["PII"], "event_id": "ev-42"}


def test_splunk_tile_streams_then_shows_down_when_the_collector_fails():
    lab = Lab()
    app, c = make(lab, **SPLUNK)
    c.post("/s/review/run", data={"example": "0"})
    t = tile(text(c.get("/status/tiles")), "Splunk")
    assert "Streaming" in t and "1 event sent" in t
    lab.splunk_event = 403
    c.post("/s/review/run", data={"example": "0"})
    t = tile(text(c.get("/status/tiles")), "Splunk")
    assert "dot-fail" in t and "Not sending" in t and "Splunk returned HTTP 403 · 1 not sent" in t
    c.post("/s/review/run", data={"example": "0"})
    events = [r for r in lab.to("splunk.lab") if r.url.path.endswith("/event")]
    assert len(events) == 2
    s = app.state.stats
    assert (s.events_sent, s.events_failed, s.events_skipped) == (1, 1, 1)


def test_an_unhealthy_collector_gets_no_events():
    lab = Lab(splunk_health=503)
    app, c = make(lab, **SPLUNK)
    r = c.post("/s/review/run", data={"example": "0"})
    assert LABEL in text(r)
    assert [x for x in lab.to("splunk.lab") if x.url.path.endswith("/event")] == []
    assert app.state.stats.events_skipped == 1


def test_an_unhealthy_collector_turns_the_tile_and_the_header_dot_red():
    lab = Lab(splunk_health=503)
    app, c = make(lab, **SPLUNK)
    t = tile(text(c.get("/status/tiles")), "Splunk")
    assert "dot-fail" in t and "HTTP 503" in t
    assert "dot-fail" in c.get("/api/checks?view=dot", headers={"hx-request": "1"}).text
    assert [r["name"] for r in c.get("/api/checks").json()] == ["App", "Fast model", "Smart model", "Splunk"]


def test_splunk_is_left_out_of_checks_when_not_set_up():
    lab = Lab()
    app, c = make(lab)
    assert [r["name"] for r in c.get("/api/checks").json()] == ["App", "Fast model", "Smart model"]
    assert lab.to("splunk.lab") == []


def where(**answers):
    """A resolver that knows only the hosts it is given; any other name does not resolve."""
    async def resolver(host):
        if host not in answers:
            raise OSError("unknown host")
        return answers[host]
    return resolver


def test_endpoints_are_on_site_by_cluster_name_private_address_allowlist_or_dns():
    from baseapp.services import locate
    s = Settings.from_env({"LLM_FAST_URL": "http://nim-fast.ai.svc:8000/v1", "LLM_FAST_MODEL": "m",
                           "LLM_SMART_URL": "https://198.18.133.10/v1", "LLM_SMART_MODEL": "m",
                           "AIDEFENSE_URL": "https://aid.dcloud.example", "AIDEFENSE_API_KEY": "k",
                           "SPLUNK_HEC_URL": "https://splunk.corp.example:8088", "SPLUNK_HEC_TOKEN": "t",
                           "ONSITE_DOMAINS": ".dcloud.example"})
    found = asyncio.run(locate(s, where(**{"splunk.corp.example": ["10.1.2.3"]})))
    assert [(e.name, e.onsite, e.why) for e in found] == [
        ("Fast model", True, "cluster-internal name"), ("Smart model", True, "private address"),
        ("AI Defense", True, "listed in ONSITE_DOMAINS"), ("Splunk", True, "resolves to a private address")]
    assert [e.gets_input for e in found] == [True, True, True, False]
    mock = Settings.from_env({"LLM_MOCK": "1", "LLM_FAST_URL": "https://8.8.8.8/v1", "LLM_FAST_MODEL": "m"})
    assert asyncio.run(locate(mock, where())) == []


def test_shared_address_space_counts_as_on_site():
    from baseapp.services import locate
    s = Settings.from_env({"LLM_FAST_URL": "https://nim.apps.lab.example/v1", "LLM_FAST_MODEL": "m",
                           "LLM_SMART_URL": "https://100.64.10.20/v1", "LLM_SMART_MODEL": "m"})
    found = asyncio.run(locate(s, where(**{"nim.apps.lab.example": ["100.65.0.53"]})))
    assert [(e.onsite, e.why) for e in found] == [(True, "resolves to a private address"), (True, "private address")]


def test_public_or_unresolvable_endpoints_are_flagged():
    from baseapp.services import locate
    s = Settings.from_env({"LLM_FAST_URL": "https://api.models.example/v1", "LLM_FAST_MODEL": "m",
                           "LLM_SMART_URL": "https://8.8.8.8/v1", "LLM_SMART_MODEL": "m"})
    found = asyncio.run(locate(s, where(**{"api.models.example": ["10.0.0.1", "34.1.2.3"]})))
    assert [(e.onsite, e.why) for e in found] == [(False, "resolves to a public address"), (False, "public address")]
    gone = asyncio.run(locate(s, where()))
    assert gone[0].why == "does not resolve"


def test_a_public_model_turns_air_gap_private_data_residency_and_the_chip_amber():
    lab = Lab()
    app, c = make(lab, LLM_FAST_URL="https://8.8.4.4/v1", resolver=where())
    page = text(c.get("/status/tiles"))
    for name in ("App air-gapped", "Private data", "Data residency"):
        t = tile(page, name)
        assert "dot-fail" in t and "Not confirmed" in t and "8.8.4.4: public address" in t
    assert re.search(r'dot-fail" aria-hidden="true"></span>\s*<span>Air-gapped</span>\s*<strong>Not confirmed',
                     text(c.get("/s/review")))


def test_an_external_splunk_breaks_the_air_gap_but_not_private_data():
    lab = Lab()
    app, c = make(lab, SPLUNK_HEC_URL="https://splunk.cloud.example", SPLUNK_HEC_TOKEN="t",
                  resolver=where(**{"splunk.cloud.example": ["52.1.2.3"]}))
    page = text(c.get("/status/tiles"))
    assert "Not confirmed" in tile(page, "App air-gapped")
    assert "splunk.cloud.example: resolves to a public address" in tile(page, "App air-gapped")
    assert "On-site" in tile(page, "Private data") and "In-region" in tile(page, "Data residency")


def test_all_on_site_endpoints_keep_the_tiles_green():
    lab = Lab()
    app, c = make(lab, **AID, **SPLUNK)
    t = tile(text(c.get("/status")), "App air-gapped")
    assert "dot-ok" in t and "0 external calls · 4 endpoints on-site" in t
    assert "MCP servers, go out through AI Defense" in t


def summary_line(page: str) -> str:
    block = page.split('<div class="status-summary')[1].split("</div>")[0]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", block.split(">", 1)[1])).strip()


def test_summary_says_all_ready_and_names_services_not_connected():
    app, c = make(Lab(), **AID, **SPLUNK)
    line = summary_line(text(c.get("/status/tiles")))
    assert line.startswith("Ready to build App and both models are answering. Checked ") and line.endswith(" UTC")
    app, c = make(Lab())
    assert summary_line(text(c.get("/status/tiles"))).startswith(
        "Ready to build App and both models are answering. Not connected: AI Defense, Splunk")


def test_summary_counts_what_needs_attention():
    app, c = make(Lab(), SPLUNK_HEC_URL="https://splunk.cloud.example", SPLUNK_HEC_TOKEN="t",
                  resolver=where(**{"splunk.cloud.example": ["52.1.2.3"]}))
    page = text(c.get("/status/tiles"))
    assert 'class="status-summary summary-fail"' in page
    assert summary_line(page).startswith("1 needs attention App air-gapped Checked")
    app, c = make(Lab(), LLM_FAST_URL="https://8.8.4.4/v1", resolver=where())
    assert summary_line(text(c.get("/status/tiles"))).startswith(
        "3 need attention App air-gapped, Private data, Data residency")


def test_summary_is_checking_until_the_first_check_then_mock_mode(tmp_path):
    c = TestClient(create_app(Settings.from_env({"APP_DIR": str(tmp_path), "LLM_MOCK": "1"})))
    assert summary_line(text(c.get("/status"))).startswith("Checking…")
    assert summary_line(text(c.get("/status/tiles"))).startswith("Mock mode The app is running without models")


def test_tiles_and_blocked_notice_have_no_external_urls():
    lab = Lab(inspect=(UNSAFE,))
    app, c = make(lab, **AID, **SPLUNK)
    for body in (c.get("/status").text, c.post("/s/review/run", data={"example": "0"}).text):
        urls = re.findall(r"https?://[^\s\"')]+", body)
        assert [u for u in urls if not u.startswith("http://www.w3.org/")] == []


def route_of(page: str) -> tuple[list[tuple[str, str]], str]:
    block = page.split('<section class="status-route')[1].split("</section>")[0]
    hops = re.findall(r'<li class="hop hop-(\w+)">.*?<strong>([^<]+)</strong>', block, re.S)
    note = re.sub(r"\s+", " ", block.split('<p class="route-note">')[1].split("</p>")[0]).strip()
    return [(name, state) for state, name in hops], note


def test_route_strip_colors_each_hop_by_its_tile():
    app, c = make(Lab(), **AID, **SPLUNK)
    c.get("/api/checks")
    hops, note = route_of(text(c.get("/status/tiles")))
    assert [n for n, _ in hops] == ["Your browser", "Your app", "AI Defense", "Models", "Splunk"]
    assert note == "Every hop after your browser is inside dCloud lab."
    app, c = make(Lab())
    hops, _ = route_of(text(c.get("/status")))
    assert dict(hops)["AI Defense"] == "skip" and dict(hops)["Splunk"] == "skip"


def test_route_strip_says_when_a_hop_is_not_on_site():
    app, c = make(Lab(), LLM_FAST_URL="https://8.8.4.4/v1", resolver=where())
    _, note = route_of(text(c.get("/status/tiles")))
    assert note == "Not every hop after your browser is shown to be inside dCloud lab. See Security."


def test_route_note_names_a_red_hop_even_when_everything_is_on_site():
    app, c = make(Lab(aid_health=503), **AID)
    c.post("/s/review/run", data={"example": "0"})
    hops, note = route_of(text(c.get("/status/tiles")))
    assert dict(hops)["AI Defense"] == "fail"
    assert note == "Every hop after your browser is inside dCloud lab. Needs attention: AI Defense."


def switch(c, name, on):
    return c.post(f"/status/services/{name}", data={"on": "1" if on else "0"}, headers={"hx-request": "true"})


def status_chips(page: str) -> str:
    return page.split('id="status-chips"')[1].split("</div>")[0]


def test_switching_ai_defense_off_skips_it_and_says_why():
    lab = Lab()
    app, c = make(lab, **AID)
    r = switch(c, "aidefense", False)
    assert r.status_code == 200 and "baseapp_off=aidefense" in r.headers["set-cookie"]
    assert "samesite=lax" in r.headers["set-cookie"].lower() and "Path=/" in r.headers["set-cookie"]
    assert "Off" in tile(text(r), "AI Defense") and 'aria-checked="false"' in tile(text(r), "AI Defense")
    assert 'id="switch-aidefense"' in tile(text(r), "AI Defense")
    assert 'aria-label="Use for my runs: AI Defense"' in tile(text(r), "AI Defense")  # starts with the visible label
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert lab.inspections() == [] and "Not checked by AI Defense: switched off on System status" in frag
    page = text(c.get("/s/review"))
    assert "AI Defense" in status_chips(page) and "only to AI Defense" not in page
    assert "Switched off: AI Defense" in text(c.get("/status/tiles"))
    assert 'aria-checked="true"' in tile(text(switch(c, "aidefense", True)), "AI Defense")
    c.post("/s/review/run", data={"example": "0"})
    assert len(lab.inspections()) == 2 and "only to AI Defense" in text(c.get("/s/review"))


def test_api_runs_ignore_the_switch():
    lab = Lab()
    app, c = make(lab, **AID)
    switch(c, "aidefense", False)
    assert c.post("/api/screens/review/run", json={"example": 0}).json()["aidefense_checks"] == 2


def test_splunk_off_sends_and_counts_nothing_even_for_blocked_runs():
    lab = Lab(inspect=(UNSAFE,))
    app, c = make(lab, **AID, **SPLUNK)
    switch(c, "splunk", False)
    c.post("/s/review/run", data={"example": "0"})
    c.post("/s/review/run", data={"example": "0"})
    assert "notice-fail" in c.post("/s/review/run", data={}).text
    assert len(lab.inspections()) == 2
    assert [r for r in lab.to("splunk.lab") if not r.url.path.endswith("/health")] == []
    s = app.state.stats
    assert (s.events_sent, s.events_failed, s.events_skipped) == (0, 0, 0)


def test_switch_route_refuses_plain_posts_and_unknown_services():
    app, c = make(Lab(), **AID)
    switch(c, "aidefense", False)
    plain = c.post("/status/services/aidefense", data={"on": "1"})
    unknown = switch(c, "models", True)
    assert (plain.status_code, unknown.status_code) == (403, 404)
    assert "set-cookie" not in plain.headers and "set-cookie" not in unknown.headers
    assert c.cookies["baseapp_off"] == "aidefense"


def test_a_switched_off_service_that_is_down_does_not_turn_the_header_dot_amber():
    app, c = make(Lab(aid_health=503), **AID)
    dot = lambda: c.get("/api/checks?view=dot", headers={"hx-request": "true"}).text
    assert "dot-fail" in dot()
    switch(c, "aidefense", False)
    assert "dot-ok" in dot()


def test_switching_both_back_on_clears_the_cookie():
    app, c = make(Lab(), **AID, **SPLUNK)
    switch(c, "aidefense", False)
    switch(c, "splunk", False)
    assert c.cookies.get("baseapp_off") == "aidefense.splunk"
    switch(c, "aidefense", True)
    assert c.cookies.get("baseapp_off") == "splunk"
    switch(c, "splunk", True)
    assert "baseapp_off" not in c.cookies
