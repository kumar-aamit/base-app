import json

import httpx
from fastapi.testclient import TestClient

from baseapp import check, smoke
from baseapp.main import create_app
from baseapp.pin import tree_hash
from tests.test_llm_runner import make_app


def run_check(tmp_path, capsys, **kw):
    code = check.main(app_dir=tmp_path, **kw)
    return code, capsys.readouterr().out


def test_good_app_passes(tmp_path, capsys):
    make_app(tmp_path)
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out
    assert "ok    triage: example \"Spray\"" in out and "All checks passed" in out


def test_low_contrast_brand_fails(tmp_path, capsys):
    make_app(tmp_path)
    app_yaml = tmp_path / "app.yaml"
    app_yaml.write_text(app_yaml.read_text().replace("#17202B", "#FFD54F") if "#17202B" in app_yaml.read_text()
                        else app_yaml.read_text() + "brand: \"#FFD54F\"\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "brand #FFD54F" in out and "4.5" in out


def test_external_url_fails(tmp_path, capsys):
    make_app(tmp_path)
    p = tmp_path / "prompts" / "triage.md"
    p.write_text(p.read_text() + "\nSee https://example.com/help\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "app/prompts/triage.md line" in out and "https://example.com/help" in out


def test_non_stdlib_hook_import_fails(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text("import requests\n\ndef prepare(ctx):\n    return {}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "app/hooks.py line 1: requests is not in the Python standard library" in out


def test_screen_without_examples_fails(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    text = s.read_text()
    s.write_text(text[: text.index("examples:")])
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "triage: add at least one example" in out


def test_broken_yaml_reports_and_stops(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "screens" / "triage.yaml").write_text("title: [\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "app/screens/triage.yaml" in out


def test_knowledge_outside_app_fails(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace("knowledge: knowledge", "knowledge: ../knowledge"))
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and 'FAIL  app/screens/triage.yaml: knowledge: "../knowledge' in out and "uses .. to leave app/" in out


def test_mock_citing_a_passage_the_search_did_not_find_fails(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace('source: "[1]"', 'source: "[3]"'))
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "mock cites [3] but the knowledge search found 1 passage(s)" in out


def test_prompt_that_never_uses_an_input_fails(tmp_path, capsys):
    make_app(tmp_path, prompt="Give a verdict on the alert.\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "app/prompts/triage.md never uses the input alert" in out and "{{ alert }}" in out


def test_input_read_only_by_hooks_passes(tmp_path, capsys):
    make_app(tmp_path, prompt="Alert:\n{{ alert }}\nFailures: {{ failed }}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_select_options_that_are_not_plain_text_fail(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace(
        "  - {name: logs, type: file, optional: true}\n",
        "  - {name: logs, type: file, optional: true}\n"
        "  - {name: client, type: select, optional: true, options: [{CL-1001: Mara Lindqvist}]}\n"))
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "options: {'CL-1001': 'Mara Lindqvist'} is not plain text" in out


def test_pin_mismatch_fails(tmp_path, capsys):
    (tmp_path / "app").mkdir()
    make_app(tmp_path / "app")
    platform = tmp_path / "platform"
    (platform / "baseapp").mkdir(parents=True)
    (platform / "baseapp" / "x.py").write_text("a = 1\n")
    (platform / "PIN").write_text(tree_hash(platform / "baseapp") + "\n")
    assert run_check(tmp_path / "app", capsys, platform_dir=platform)[0] == 0
    (platform / "baseapp" / "x.py").write_text("a = 2\n")
    code, out = run_check(tmp_path / "app", capsys, platform_dir=platform)
    assert code == 1 and "platform/ was changed" in out


def test_missing_pin_skips_the_platform_comparison(tmp_path, capsys):
    (tmp_path / "app").mkdir()
    make_app(tmp_path / "app")
    (tmp_path / "platform" / "baseapp").mkdir(parents=True)
    code, out = run_check(tmp_path / "app", capsys, platform_dir=tmp_path / "platform")
    assert code == 0 and "skip  platform/PIN not found" in out


def recording_fetch(screens, calls):
    def fetch(method, url, body=None, timeout=None):
        calls.append((url, body, timeout))
        if url.endswith("/api/version"):
            return 200, {"commit": "abc"}
        if url.endswith("/api/screens"):
            return 200, screens
        return 200, {"mocked": True}
    return fetch


def test_smoke_runs_an_example(tmp_path, capsys):
    tc = TestClient(create_app(make_app(tmp_path)))

    def fetch(method, url, body=None, timeout=None):
        r = tc.request(method, url.replace("https://app.example", ""), json=body)
        return r.status_code, r.json()

    code = smoke.main(url="https://app.example", fetch=fetch, env={})
    out = capsys.readouterr().out
    assert code == 0, out
    assert "triage" in out and "Spray" in out and "mock" in out


def test_smoke_runs_the_first_example_of_each_screen_unless_smoke_all(capsys):
    screens = [{"name": "a", "examples": ["A1", "A2", "A3"]}, {"name": "b", "examples": ["B1"]}]
    calls = []
    assert smoke.main(url="https://x.example.com", fetch=recording_fetch(screens, calls), env={}) == 0
    runs = [(u, b, t) for u, b, t in calls if u.endswith("/run")]
    assert [(u.split("/")[-2], b) for u, b, _ in runs] == [("a", {"example": 0}), ("b", {"example": 0})]
    assert calls[0] == ("https://x.example.com/api/version", None, 5.0)
    assert "SMOKE_ALL=1 make smoke runs the other 2 too" in capsys.readouterr().out
    calls.clear()
    smoke.main(url="https://x.example.com", fetch=recording_fetch(screens, calls), env={"SMOKE_ALL": "1"})
    assert len([c for c in calls if c[0].endswith("/run")]) == 4


def test_smoke_skips_when_the_app_is_unreachable(capsys):
    def fetch(method, url, body=None, timeout=None):
        raise httpx.ConnectError("no route to host")
    assert smoke.main(url="https://x.example.com", fetch=fetch, env={}) == 0
    assert "skipped: https://x.example.com is not reachable from this machine" in capsys.readouterr().out


def test_smoke_reads_app_url_from_the_repo_variable(capsys, monkeypatch):
    seen = []
    monkeypatch.setattr(smoke.lab, "git", lambda *a: "https://gitea.example.com/admin/team-7.git")
    monkeypatch.setattr(smoke.lab, "fetch_json", lambda url, token="", insecure=True, timeout=10:
                        seen.append(url) or {"data": "https://team-7.apps.example.com"})
    env = {"GITEA_INSTANCE_URL": "https://gitea.example.com", "GITEA_TOKEN": "t"}
    calls = []
    assert smoke.main(fetch=recording_fetch([{"name": "a", "examples": ["A"]}], calls), env=env) == 0
    assert seen == ["https://gitea.example.com/api/v1/repos/admin/team-7/actions/variables/APP_URL"]
    assert calls[0][0] == "https://team-7.apps.example.com/api/version"


def test_smoke_without_a_url_asks_for_it(capsys):
    assert smoke.main(env={}) == 1
    assert "Ask the user" in capsys.readouterr().out


def test_smoke_reports_errors(capsys):
    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/version"):
            return 200, {}
        if url.endswith("/api/screens"):
            return 200, [{"name": "triage", "title": "T", "examples": ["A", "B"]}]
        if body == {"example": 1}:
            raise httpx.ReadTimeout("slow")
        return 422, {"error": "the smart model is unreachable"}

    assert smoke.main(url="https://x", fetch=fetch, env={"SMOKE_ALL": "1"}) == 1
    out = capsys.readouterr().out
    assert "the smart model is unreachable" in out and "no answer within 150 s" in out and "2 example(s) failed" in out


def test_api_screens_lists_examples(tmp_path):
    tc = TestClient(create_app(make_app(tmp_path)))
    assert tc.get("/api/screens").json() == [{"name": "triage", "title": "Triage an alert", "examples": ["Spray"]}]
