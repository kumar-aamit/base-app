import json
import subprocess

import httpx
from fastapi.testclient import TestClient

from baseapp import check, smoke
from baseapp.main import create_app
from baseapp.pin import tree_hash
from baseapp.seed import manifest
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
    assert 'use a darker color, like brand: "#8A732B"' in out
    assert check.contrast_with_white(check.darker("#FFD54F")) >= check.WHITE_TEXT_MIN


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


def test_broken_yaml_reports_and_skips_what_depends_on_it(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "screens" / "triage.yaml").write_text("title: [\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "FAIL  app/screens/triage.yaml: invalid YAML" in out
    assert "skip  triage: input-use check and examples skipped: fix the above first" in out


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


def test_mock_table_rows_without_the_declared_columns_fail(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text()
                 .replace("  - checklist: {title: Next steps}\n",
                          "  - checklist: {title: Next steps}\n"
                          "  - table: {key: checks, title: Checks, columns: [Check, Result, Detail]}\n")
                 .replace("      checklist:\n",
                          "      checks:\n        - {name: Check, type: text, value: Failed logins}\n      checklist:\n"))
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ('triage: example "Spray": the answer did not fit the screen: checks row 1 has name, type, value; '
            'each row needs Check, Result, Detail; make the mock in app/screens/triage.yaml examples[0] match '
            'the answer blocks') in out


def test_hook_key_the_prompt_never_uses_fails(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def prepare(ctx):\n"
        "    return {'failed': ctx.inputs['logs'].count('FAIL'), 'check_rows': 'Failures | Warn | 2'}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ("FAIL  app/prompts/triage.md never uses check_rows from prepare(ctx): add {{ check_rows }} to the "
            "prompt, or stop returning it") in out
    assert "failed" not in next(line for line in out.splitlines() if "prepare(ctx)" in line)


def test_every_unused_hook_name_is_named_in_one_line(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def prepare(ctx):\n"
        "    return {'failed': 1, 'desk_risk': 10, 'desk_risk_label': 'High', 'checked_at': '09:30'}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and out.count("FAIL") == 1
    assert ("FAIL  app/prompts/triage.md never uses checked_at, desk_risk, desk_risk_label from prepare(ctx): "
            "add {{ checked_at }}, {{ desk_risk }} and {{ desk_risk_label }} to the prompt, or stop returning "
            "them\n") in out
    assert "\n1 problem: fix it, then run make check again.\n" in out


def test_hook_keys_from_every_return_of_prepare_are_checked(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def prepare(ctx):\n"
        "    def helper():\n"
        "        return {'not_returned': 1}\n"
        "    if not ctx.inputs['logs']:\n"
        "        return {'failed': 0, 'desk_risk': 10}\n"
        "    return {'failed': ctx.inputs['logs'].count('FAIL'), **{'unpacked': helper()}}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "app/prompts/triage.md never uses desk_risk from prepare(ctx)" in out
    assert "not_returned" not in out and "unpacked" not in out


def test_hook_that_returns_a_variable_is_not_checked_for_unused_keys(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def prepare(ctx):\n"
        "    out = {'failed': ctx.inputs['logs'].count('FAIL'), 'extra': 1}\n"
        "    return out\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_independent_problems_across_files_and_screens_all_appear_in_one_run(tmp_path, capsys):
    make_app(tmp_path, prompt="Verdict for:\n{{ logs }}\n")
    (tmp_path / "app.yaml").write_text('name: Alert Triage\nbrand: "#FFD54F"\nscreens: [triage, notes]\n')
    screen = (tmp_path / "screens" / "triage.yaml").read_text()
    (tmp_path / "screens" / "triage.yaml").write_text(screen.replace("knowledge: knowledge/", "knowledge: policies/"))
    (tmp_path / "screens" / "notes.yaml").write_text(screen)
    (tmp_path / "hooks.py").write_text("import requests\n\n" + (tmp_path / "hooks.py").read_text())
    code, out = run_check(tmp_path, capsys)
    fails = [line for line in out.splitlines() if line.startswith("FAIL")]
    assert code == 1 and fails == [
        "FAIL  app/hooks.py line 1: requests is not in the Python standard library; hooks.py can only use the "
        "standard library, so remove the import and use csv, json, re, datetime or ctx.data() instead",
        "FAIL  app/screens/triage.yaml has knowledge: policies/ but app/policies/ is missing: create "
        "app/policies/ with at least one .md document, or remove the knowledge line",
        "FAIL  app/screens/notes.yaml needs app/prompts/notes.md: create it and use every input in it: "
        "{{ alert }}, {{ logs }}",
        "FAIL  app/prompts/triage.md never uses the input alert, so the model never sees it: add {{ alert }} "
        "to the prompt",
        'FAIL  app/app.yaml: brand #FFD54F is too light for white text (1.4:1, needs 4.5:1); use a darker '
        'color, like brand: "#8A732B", the same hue darkened',
    ]
    assert "\n5 problems: fix them all, then run make check again; the 3 skipped check(s) run then.\n" in out


def test_app_yaml_problems_are_all_listed_and_screens_still_checked(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "app.yaml").write_text("name: Alert Triage\nmark: zz\ncolour: red\nscreens: [triage]\n")
    (tmp_path / "prompts" / "triage.md").unlink()
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert 'FAIL  app/app.yaml: colour: unknown field "colour"' in out
    assert 'FAIL  app/app.yaml: mark: mark "zz" is not valid' in out
    assert "FAIL  app/screens/triage.yaml needs app/prompts/triage.md: create it" in out
    assert "ok    brand #17202B is readable" in out
    assert "\n3 problems: fix them all" in out


def test_dependent_checks_are_skipped_not_reported_as_more_failures(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "prompts" / "triage.md").unlink()
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and out.count("FAIL") == 1
    assert "FAIL  app/screens/triage.yaml needs app/prompts/triage.md: create it" in out
    assert ("skip  app/hooks.py: the check that the prompts use every name prepare(ctx) returns skipped: "
            "fix the above first") in out
    assert "skip  triage: input-use check and examples skipped: fix the above first" in out
    assert "\n1 problem: fix it, then run make check again; the 2 skipped check(s) run then.\n" in out


def test_a_prompt_jinja_error_is_reported_once_and_its_examples_skipped(tmp_path, capsys):
    make_app(tmp_path, prompt="{{ alert }}\n{% if logs %}{{ logs }} {{ failed }}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and out.count("FAIL") == 1
    assert "FAIL  app/prompts/triage.md line 2: Unexpected end of template" in out
    assert "fix the Jinja2 there" in out
    assert "skip  triage: input-use check and examples skipped: fix the above first" in out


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


def seeded_repo(root):
    """A lab repo as build-lab-repo.sh writes it: app/, a few seeded files, platform/PIN and platform/SEED."""
    (root / "app").mkdir(parents=True)
    make_app(root / "app")
    (root / "platform" / "baseapp").mkdir(parents=True)
    (root / "platform" / "baseapp" / "x.py").write_text("a = 1\n")
    (root / "catalog" / "trade-ticket-check").mkdir(parents=True)
    (root / "catalog" / "trade-ticket-check" / "step-1-build.md").write_text("Build it.\n")
    (root / "examples" / "alert-triage").mkdir(parents=True)
    (root / "examples" / "alert-triage" / "README.md").write_text("Example.\n")
    (root / "AGENTS.md").write_text("Rules.\n")
    (root / "platform" / "PIN").write_text(tree_hash(root / "platform" / "baseapp") + "\n")
    (root / "platform" / "SEED").write_text(manifest(root))
    return root


def check_repo(root, capsys):
    return run_check(root / "app", capsys, platform_dir=root / "platform")


def test_seeded_repo_with_changes_only_in_app_passes(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "app" / "data").mkdir(exist_ok=True)
    (root / "app" / "data" / "prices.csv").write_text("instrument,last\nBTC_USD,1\n")
    (root / "app" / "__pycache__").mkdir(exist_ok=True)
    (root / "lab.env").write_text("LLM_MOCK=1\n")
    (root / "README.md").write_text("team-4\n")
    code, out = check_repo(root, capsys)
    assert code == 0, out
    assert "ok    nothing was added or changed outside app/" in out


def test_new_readme_inside_a_seeded_folder_still_fails(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "examples" / "trade-ticket-check").mkdir()
    (root / "examples" / "trade-ticket-check" / "README.md").write_text("Notes.\n")
    code, out = check_repo(root, capsys)
    assert code == 1
    assert "FAIL  examples/trade-ticket-check/README.md is a new file in examples/" in out


def test_files_added_at_the_repo_root_fail_with_where_to_move_them(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "data").mkdir()
    (root / "data" / "clients.csv").write_text("client_id\nCL-1001\n")
    (root / "knowledge").mkdir()
    (root / "knowledge" / "price-checks.md").write_text("# Desk policy\n")
    code, out = check_repo(root, capsys)
    assert code == 1
    assert "FAIL  data/clients.csv is outside app/; move it to app/data/clients.csv. Only app/ is yours." in out
    assert "FAIL  knowledge/price-checks.md is outside app/; move it to app/knowledge/price-checks.md." in out


def test_new_file_in_examples_fails(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "examples" / "trade-ticket-check").mkdir()
    (root / "examples" / "trade-ticket-check" / "TKT-4-0401.yaml").write_text("ticket: x\n")
    code, out = check_repo(root, capsys)
    assert code == 1
    assert "examples/trade-ticket-check/TKT-4-0401.yaml is a new file in examples/, which is not yours" in out


def test_changed_catalog_file_fails(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "catalog" / "trade-ticket-check" / "step-1-build.md").write_text("Build something else.\n")
    code, out = check_repo(root, capsys)
    assert code == 1 and "catalog/trade-ticket-check/step-1-build.md was changed; only edit app/." in out


def test_many_stray_files_are_capped(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "data").mkdir()
    for i in range(14):
        (root / "data" / f"f{i:02}.csv").write_text("x\n")
    code, out = check_repo(root, capsys)
    assert code == 1 and out.count("is outside app/") == 10 and "and 4 more file(s) outside app/" in out


def test_committed_stray_files_fail_and_gitignored_files_do_not(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / ".gitignore").write_text("lab.env\nscratch/\n")
    (root / "platform" / "SEED").write_text(manifest(root))
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "scratch").mkdir()
    (root / "scratch" / "notes.txt").write_text("ignored\n")
    (root / "knowledge").mkdir()
    (root / "knowledge" / "order-limits.md").write_text("# Desk policy\n")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run([*git, "commit", "-qm", "seed and a stray file"], cwd=root, check=True)
    code, out = check_repo(root, capsys)
    assert code == 1 and "knowledge/order-limits.md is outside app/" in out and "scratch/" not in out


def test_lab_repo_without_seed_skips_the_outside_app_check(tmp_path, capsys):
    root = seeded_repo(tmp_path)
    (root / "platform" / "SEED").unlink()
    (root / "data").mkdir()
    (root / "data" / "clients.csv").write_text("x\n")
    code, out = check_repo(root, capsys)
    assert code == 0 and "skip  platform/SEED not found" in out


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
