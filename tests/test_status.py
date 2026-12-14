import html as htmllib
import json
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from baseapp.config import Settings, app_version
from baseapp.main import create_app
from baseapp.screens import ScreenError, load_screen

ROOT = Path(__file__).resolve().parent.parent
NETCONF = ROOT / "examples" / "netconf-guard" / "app"


def client(app_dir, **env):
    settings = Settings.from_env({"APP_DIR": str(app_dir), "LLM_MOCK": "1", "SITE_NAME": "dCloud lab", **env})
    return TestClient(create_app(settings))


def text(r) -> str:
    return htmllib.unescape(r.text)


def test_version_comes_from_app_version_then_the_openshift_build_number():
    assert app_version({"APP_VERSION": "7"}) == "7"
    assert app_version({"OPENSHIFT_BUILD_NAME": "user-7-12"}) == "12"
    assert app_version({}) == "dev"


def test_status_page_has_twelve_tiles_with_meanings_and_no_header_badge(tmp_path):
    page = text(client(tmp_path).get("/status"))
    names = re.findall(r'<span class="tile-name">([^<]+)</span>', page)
    assert names == ["App", "Knowledge", "Fast model", "Smart model", "Model version", "AI Defense", "App air-gapped",
                     "Private data", "Data residency", "Splunk", "Token cost", "Under load"]
    assert page.count('role="tooltip"') == 12
    labels = re.findall(r'<h2 class="group-label" id="group-\w+">([^<]+)</h2>', page)
    assert labels == ["App", "Models", "Security", "Observability", "Try it"]
    assert "Air-gap capable" not in page and "status-link" not in page


def test_every_tile_is_in_exactly_one_section(tmp_path):
    from baseapp.status import TILE_GROUPS, Stats, tiles
    ids = [t.id for t in tiles(Settings.from_env({"APP_DIR": str(tmp_path)}), "lab", Stats(), {})]
    grouped = [i for _, _, members in TILE_GROUPS for i in members]
    assert sorted(grouped) == sorted(ids)


def test_model_tile_lists_both_models_with_precision(tmp_path):
    page = text(client(tmp_path, LLM_FAST_MODEL="meta-llama/Llama-3.1-8B-Instruct",
                       LLM_SMART_MODEL="nvidia/nemotron-3.5-super",
                       LLM_FAST_PRECISION="FP8", LLM_SMART_PRECISION="NVFP4").get("/status"))
    assert "smart NVFP4 · fast FP8" in status_tile(page, "Model version")


def test_model_tile_claims_no_precision_unless_set(tmp_path):
    page = text(client(tmp_path, LLM_FAST_MODEL="meta-llama/Llama-3.1-8B-Instruct",
                       LLM_SMART_MODEL="nvidia/nemotron-3.5-super").get("/status"))
    assert "fixed until you change them" in status_tile(page, "Model version")
    metric = status_tile(page, "Model version").split('<span class="tile-metric">')[1].split("</span>")[0]
    assert "Llama-3.1-8B-Instruct" not in metric
    assert "NVFP4" not in page and "FP8" not in page


def test_footer_shows_app_version_build_and_platform(tmp_path):
    page = text(client(tmp_path, APP_COMMIT="7c20d4b1aa", OPENSHIFT_BUILD_NAME="user-7-3").get("/"))
    footer = page.split('<footer class="app-footer">')[1]
    assert "Mock App <strong>v3</strong>" in footer and "<code>7c20d4b</code>" in footer
    assert "deployed" in footer and "base-app 0.3.0" in footer
    assert "OpenShift" not in footer


def test_ask_and_load_in_mock_mode_say_no_model_was_called(tmp_path):
    c = client(tmp_path)
    assert "Mock answer: no model was called" in c.post("/status/ask/fast").text
    assert "Mock mode: no model was called" in c.post("/status/load").text
    assert c.post("/status/ask/huge").status_code == 404


def fake_models(handler):
    def make(tmp_path):
        settings = Settings.from_env({"APP_DIR": str(tmp_path), "LLM_FAST_URL": "http://fast/v1",
                                      "LLM_FAST_MODEL": "meta-llama/Llama-3.1-8B-Instruct",
                                      "LLM_SMART_URL": "http://smart/v1", "LLM_SMART_MODEL": "nvidia/nemotron-3.5-super"})
        app = create_app(settings)
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return app, TestClient(app)
    return make


def reply(content, tokens=40):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                      "usage": {"total_tokens": tokens}})


def test_ask_names_the_model_counts_tokens_and_costs_nothing(tmp_path):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return reply("<think>hmm</think>Failed login, medium severity.", tokens=52)
    app, c = fake_models(handler)(tmp_path)
    frag = text(c.post("/status/ask/fast"))
    assert "Failed login, medium severity." in frag and "<think>" not in frag
    assert "Llama-3.1-8B-Instruct" in frag and "52 tokens" in frag and "$0" in frag
    assert seen[0]["model"] == "meta-llama/Llama-3.1-8B-Instruct"
    assert app.state.stats.tokens == 52


def test_load_sends_ten_requests_to_the_fast_model(tmp_path):
    models = []

    def handler(req):
        models.append(json.loads(req.content)["model"])
        return reply("medium", tokens=10)
    app, c = fake_models(handler)(tmp_path)
    frag = text(c.post("/status/load"))
    assert models == ["meta-llama/Llama-3.1-8B-Instruct"] * 10
    assert frag.count("<li>") == 10 and "All 10 answered by Llama-3.1-8B-Instruct" in frag
    assert app.state.stats.tokens == 100 and len(app.state.stats.load_ms) == 10


def test_netconf_screen_shows_its_chips_and_a_status_link():
    page = text(client(NETCONF).get("/s/review"))
    chips = re.findall(r"<span>([^<]+)</span>\s*<strong>([^<]+)</strong>", page)
    assert [c[0] for c in chips] == ["Air-gapped", "Configs stored", "Reviews", "Last review", "Model", "Standard"]
    assert ("Reviews", "0 · $0") in chips and ("Standard", "1 doc · 6 sections") in chips
    assert '<a class="status-link" href="/status">' in page and "Network Config Review" in page


def test_a_run_updates_the_chips_and_colors_severity_and_score():
    c = client(NETCONF)
    frag = text(c.post("/s/review/run", data={"example": "0"}))
    assert 'id="status-chips" aria-label="Status" hx-swap-oob="true"' in frag
    assert re.search(r"<span>Reviews</span>\s*<strong>1 · \$0</strong>", frag)
    assert '<span class="sev sev-high">High</span>' in frag and '<span class="sev sev-low">Low</span>' in frag
    assert 'class="score score-high"' in frag
    assert '<td class="mono">transport input ssh</td>' in frag


def test_screens_without_status_get_the_default_chips(tmp_path):
    from tests.test_llm_runner import make_app
    page = text(TestClient(create_app(make_app(tmp_path))).get("/s/triage"))
    labels = re.findall(r"<span>([^<]+)</span>\s*<strong>", page)
    assert labels == ["Air-gapped", "Data stored", "Runs", "Last answer", "Model", "Knowledge"]


def screen(tmp_path, extra: str):
    (tmp_path / "prompts").mkdir(exist_ok=True)
    (tmp_path / "screens").mkdir(exist_ok=True)
    (tmp_path / "prompts" / "s.md").write_text("{{ q }}")
    (tmp_path / "screens" / "s.yaml").write_text(
        "inputs: [{name: q, type: text}]\nanswer: [text]\n" + extra)
    return load_screen(tmp_path, "s")


def test_status_field_is_validated_with_fixes(tmp_path):
    assert screen(tmp_path, "status: off\n").status == ()
    assert [c.label for c in screen(tmp_path, "status: [airgap, {runs: Reviews}]\n").status] == ["", "Reviews"]
    with pytest.raises(ScreenError, match='chip "speed" is not valid; use one of airgap'):
        screen(tmp_path, "status: [speed]\n")
    with pytest.raises(ScreenError, match="no knowledge: folder"):
        screen(tmp_path, "status: [knowledge]\n")
    with pytest.raises(ScreenError, match="lists a chip twice"):
        screen(tmp_path, "status: [runs, runs]\n")


def test_higher_is_only_for_scores(tmp_path):
    screen(tmp_path, "")
    path = tmp_path / "screens" / "s.yaml"
    path.write_text("inputs: [{name: q, type: text}]\nanswer: [{score: {higher: worse}}]\n")
    assert load_screen(tmp_path, "s").answer[0].higher == "worse"
    path.write_text("inputs: [{name: q, type: text}]\nanswer: [{text: {higher: worse}}]\n")
    with pytest.raises(ScreenError, match="higher: worse or higher: better"):
        load_screen(tmp_path, "s")


def test_no_external_urls_on_status_page_or_fragments(tmp_path):
    c = client(tmp_path)
    for body in (c.get("/status").text, c.get("/status/tiles").text, c.post("/status/ask/smart").text,
                 c.get("/static/css/base.css").text):
        urls = re.findall(r"https?://[^\s\"')]+", body)
        assert [u for u in urls if not u.startswith("http://www.w3.org/")] == []


def status_tile(page: str, name: str) -> str:
    return page.split(f'<span class="tile-name">{name}</span>')[1].split('<div class="tile ')[0]


def test_mock_mode_greys_the_tiles_no_model_call_backs_up(tmp_path):
    page = text(client(tmp_path).get("/status/tiles"))
    for name, metric in (("App air-gapped", "nothing called"), ("Private data", "nothing sent"),
                         ("Data residency", "nothing sent"), ("Token cost", "no tokens used"),
                         ("Under load", "no GPUs used")):
        t = status_tile(page, name)
        assert "dot-skip" in t and "Mock mode" in t and metric in t, name
    assert "0 external calls" not in page and "In-region" not in page and "dedicated GPUs" not in page


def test_status_page_has_one_heading_and_says_what_the_platform_is(tmp_path):
    page = text(client(tmp_path).get("/status"))
    assert re.findall(r"<h1[^>]*>([^<]+)</h1>", page) == ["System status"]
    intro = page.split('<p class="lede status-intro">')[1].split("</p>")[0]
    assert "the agentic harness" in intro and "OpenClaw" not in intro and "dCloud lab" in intro
    assert "no model is called" in intro and "GPUs" not in intro
    assert "AI Defense" not in intro and "Splunk" not in intro


def test_intro_names_nvidia_and_the_services_only_when_they_are_there(tmp_path):
    from baseapp.status import intro
    plain = Settings.from_env({"APP_DIR": str(tmp_path), "LLM_FAST_MODEL": "m", "LLM_SMART_MODEL": "n"})
    assert "NVIDIA" not in intro(plain, "lab")
    full = Settings.from_env({"APP_DIR": str(tmp_path), "LLM_FAST_MODEL": "nvidia/a", "LLM_SMART_MODEL": "nvidia/b",
                              "AIDEFENSE_URL": "https://aid.lab", "AIDEFENSE_API_KEY": "k",
                              "SPLUNK_HEC_URL": "https://splunk.lab", "SPLUNK_HEC_TOKEN": "t"})
    text_ = intro(full, "lab")
    assert text_ == ("Describe what you need and the agentic harness builds the app. It runs in lab on NVIDIA models "
                     "and dedicated GPUs, with Cisco AI Defense checking prompts and answers and Splunk recording "
                     "run timings.")
    assert intro(plain, "lab").endswith("on the lab's own models and dedicated GPUs.")


def test_intro_and_route_agree_on_nvidia_when_only_one_model_is_set(tmp_path):
    from baseapp.status import all_nvidia, intro
    one = Settings.from_env({"APP_DIR": str(tmp_path), "LLM_SMART_MODEL": "nvidia/b"})
    assert all_nvidia(one) and "NVIDIA models" in intro(one, "lab")
    page = text(client(tmp_path, LLM_SMART_MODEL="nvidia/b").get("/status"))
    assert "<strong>NVIDIA models</strong>" in page.split('<section class="status-route')[1]
    assert not all_nvidia(Settings.from_env({"APP_DIR": str(tmp_path)}))


def test_asks_and_load_refresh_the_tiles_without_nesting_them(tmp_path):
    for partial in ("ask.html", "load.html"):
        body = (ROOT / "platform" / "baseapp" / "templates" / "partials" / partial).read_text()
        assert 'hx-target=".tile-groups"' in body and 'hx-target=".tiles"' not in body


def test_status_head_links_to_the_demos_and_back_to_the_app():
    page = text(client(NETCONF).get("/status"))
    head = page.split('<div class="status-head">')[1].split("</div>\n  <p")[0]
    assert 'href="#group-try"' in head and 'href="/s/review"' in head
    assert 'id="group-try"' in page


def test_route_strip_in_mock_mode_says_nothing_was_called(tmp_path):
    page = text(client(tmp_path, LLM_FAST_MODEL="nvidia/a", LLM_SMART_MODEL="nvidia/b").get("/status"))
    block = page.split('<section class="status-route')[1].split("</section>")[0]
    assert "NVIDIA models" in block and "Mock mode: no hop after your app is called." in block


SERVICES = {"AIDEFENSE_URL": "https://aid.lab", "AIDEFENSE_API_KEY": "k",
            "SPLUNK_HEC_URL": "https://splunk.lab", "SPLUNK_HEC_TOKEN": "t"}


def checks(aid_ok=True):
    from baseapp.health import CheckResult
    ok = {n: CheckResult(n, True, "reachable", 1) for n in ("Fast model", "Smart model", "AI Defense", "Splunk")}
    return ok if aid_ok else {**ok, "AI Defense": CheckResult("AI Defense", False, "HTTP 503", None)}


def by_id(settings, off=frozenset(), aid_ok=True):
    from baseapp.status import Stats, tiles
    return {t.id: t for t in tiles(settings, "lab", Stats(), {}, checks(aid_ok), off=off)}


def test_switched_off_reads_only_known_services():
    from baseapp.status import switched_off
    assert switched_off(None) == frozenset()
    assert switched_off("") == frozenset()
    assert switched_off(" aidefense . bogus.splunk.") == {"aidefense", "splunk"}


def test_a_switched_off_service_tile_says_off_and_keeps_its_switch(tmp_path):
    s = Settings.from_env({"APP_DIR": str(tmp_path), **SERVICES})
    t = by_id(s, off=frozenset({"aidefense"}))
    aid = t["aidefense"]
    assert (aid.status, aid.metric, aid.state, aid.switch) == ("Off", "switched off in this browser", "skip", "off")
    assert t["splunk"].switch == "on" and t["splunk"].status == "Streaming"
    assert by_id(s, off=frozenset({"aidefense"}), aid_ok=False)["aidefense"].status == "Off"
    assert by_id(s, aid_ok=False)["aidefense"].status == "Bypassed"
    assert by_id(s, off=frozenset({"splunk"}))["splunk"].status == "Off"


def test_no_switch_when_not_set_up_or_in_mock_mode(tmp_path):
    for env in ({}, {**SERVICES, "LLM_MOCK": "1"}):
        t = by_id(Settings.from_env({"APP_DIR": str(tmp_path), **env}), off=frozenset({"aidefense", "splunk"}))
        assert t["aidefense"].switch == t["splunk"].switch == ""
        assert t["aidefense"].status != "Off" and t["splunk"].status != "Off"


def test_summary_names_switched_off_services_without_asking_for_attention(tmp_path):
    from baseapp.status import summary
    s = Settings.from_env({"APP_DIR": str(tmp_path), **SERVICES})
    line = summary(list(by_id(s, off=frozenset({"aidefense"})).values()), mock=False)
    assert (line.state, line.title) == ("ok", "Ready to build")
    assert "Switched off: AI Defense" in line.detail


def test_route_shows_a_switched_off_hop_as_off_and_grey(tmp_path):
    from baseapp.status import route
    s = Settings.from_env({"APP_DIR": str(tmp_path), **SERVICES})
    hops = {h.name: h for h in route(list(by_id(s, off=frozenset({"aidefense"})).values()), "lab", False, False).hops}
    assert (hops["AI Defense"].detail, hops["AI Defense"].state) == ("off", "skip")
    hops = {h.name: h for h in route(list(by_id(s, off=frozenset({"splunk"})).values()), "lab", False, False).hops}
    assert (hops["Splunk"].detail, hops["Splunk"].state) == ("off", "skip")


def test_chip_shows_ai_defense_off_only_when_switched_off(tmp_path):
    from baseapp.status import Stats, chips
    screen = load_screen(NETCONF, "review")
    s = Settings.from_env({"APP_DIR": str(NETCONF), **SERVICES})
    off = chips(screen, s, "lab", Stats(), None, off=frozenset({"aidefense"}))
    assert (off[-1].kind, off[-1].label, off[-1].value, off[-1].state) == ("aidefense", "AI Defense", "Off", "skip")
    assert "aidefense" not in [c.kind for c in chips(screen, s, "lab", Stats(), None)]
    bare = Settings.from_env({"APP_DIR": str(NETCONF)})
    assert "aidefense" not in [c.kind for c in chips(screen, bare, "lab", Stats(), None, off=frozenset({"aidefense"}))]
