import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from baseapp import check, identifiers, smoke
from baseapp.config import Settings
from baseapp.main import create_app
from baseapp.pin import tree_hash
from baseapp.seed import manifest
from tests.test_llm_runner import PROMPT, SCREEN, make_app

ROOT = Path(__file__).resolve().parents[1]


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


def test_hooks_without_prepare_fails_and_names_what_never_runs(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text("def assess(ctx):\n    return {'failed': 1}\n\n"
                                       "def verdict(ctx):\n    return assess(ctx)\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ("FAIL  app/hooks.py has no prepare(ctx), the only function the platform runs, so assess, verdict "
            "never run: add a prepare(ctx) function that calls them and returns a dict of names for the "
            "prompt\n") in out
    assert "nothing calls" not in out
    (tmp_path / "hooks.py").write_text("")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ("FAIL  app/hooks.py has no prepare(ctx), the only function the platform runs: add a prepare(ctx) "
            "function that returns a dict of names for the prompt, or delete app/hooks.py\n") in out


def test_hook_functions_nothing_calls_fail_in_one_line(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def _count(text):\n    return text.count('FAIL')\n\n"
        "def assess(ctx):\n    return 1\n\n"
        "def verdict(ctx):\n    return assess(ctx)\n\n"
        "def checklist(ctx):\n    return []\n\n"
        "def prepare(ctx):\n    return {'failed': _count(ctx.inputs['logs'])}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and out.count("FAIL") == 1
    assert ("FAIL  app/hooks.py defines assess, verdict, checklist but nothing calls them; the platform only "
            "runs prepare(ctx): call them from prepare or delete them\n") in out
    assert "_count" not in out


def test_hook_helpers_reached_from_prepare_or_module_code_pass(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def _fails(text):\n    return text.count('FAIL')\n\n"
        "def _count(ctx):\n    return _fails(ctx.inputs['logs'])\n\n"
        "def _zero():\n    return 0\n\n"
        "RULES = [_zero]\n\n"
        "def prepare(ctx):\n"
        "    def inner():\n        return _count(ctx)\n"
        "    return {'failed': inner() + RULES[0]()}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_hook_using_a_ctx_attribute_that_does_not_exist_fails(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def _limits(ctx):\n    return ctx.clients\n\n"
        "def prepare(c):\n"
        "    logs = c.context['logs']\n"
        "    _limits(c)\n"
        "    return {'failed': c.inputs['logs'].count('FAIL') + len(c.context)}\n")
    code, out = run_check(tmp_path, capsys)
    has = "app_dir, data, extra, inputs, screen, site, text"
    fix = 'use ctx.inputs["<input name>"] for an input or ctx.data("<file>.csv") for a file in app/data/'
    assert code == 1 and out.count("which does not exist") == 2
    assert f"FAIL  app/hooks.py line 5 uses c.context, which does not exist; ctx has {has}: {fix}\n" in out
    assert f"FAIL  app/hooks.py line 2 uses ctx.clients, which does not exist; ctx has {has}: {fix}\n" in out


def test_every_hook_structure_problem_appears_in_one_run(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def assess(ctx):\n    return 1\n\n"
        "def prepare(ctx):\n    return {'failed': ctx.context}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert "FAIL  app/hooks.py defines assess but nothing calls it; the platform only runs prepare(ctx): call it " \
           "from prepare or delete it" in out
    assert "FAIL  app/hooks.py line 5 uses ctx.context, which does not exist" in out


def test_ctx_attributes_match_what_ctx_has(tmp_path):
    from baseapp.hookrunner import Ctx
    ctx = Ctx(app_dir=tmp_path, inputs={})
    assert check.ctx_attributes() == ["app_dir", "data", "extra", "inputs", "screen", "site", "text"]
    assert all(hasattr(ctx, name) for name in check.ctx_attributes())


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


EMPTY_KNOWLEDGE = ("FAIL  app/screens/triage.yaml has knowledge: knowledge/ but app/knowledge/ has no .md documents, "
                   "and git does not commit an empty folder, so the live app will not load: add at least one .md "
                   "policy or remove the knowledge line")


def test_empty_knowledge_folder_fails_because_git_does_not_commit_it(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "knowledge" / "vpn.md").unlink()
    (tmp_path / "knowledge" / ".DS_Store").write_bytes(b"\0")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and EMPTY_KNOWLEDGE in out.splitlines()


def test_knowledge_folder_with_one_md_document_passes(tmp_path, capsys):
    make_app(tmp_path)
    assert [p.name for p in (tmp_path / "knowledge").iterdir()] == ["vpn.md"]
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out
    assert "has no .md documents" not in out


def test_knowledge_folder_with_only_a_txt_document_counts_as_documents(tmp_path):
    make_app(tmp_path)
    (tmp_path / "knowledge" / "vpn.md").rename(tmp_path / "knowledge" / "vpn.txt")
    folder = (tmp_path / "knowledge").resolve()
    assert check.empty_knowledge(tmp_path, "triage", folder, set()) is None


def test_knowledge_folder_with_no_document_the_search_reads_names_what_it_has(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "knowledge" / "vpn.md").rename(tmp_path / "knowledge" / "vpn.pdf")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ("FAIL  app/screens/triage.yaml has knowledge: knowledge/ but app/knowledge/ has no .md documents, only "
            "vpn.pdf, so the knowledge search finds nothing: add at least one .md policy or remove the knowledge "
            "line") in out.splitlines()


def git_app(tmp_path, gitignore):
    make_app(tmp_path)
    (tmp_path / ".gitignore").write_text(gitignore)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)


def test_app_files_git_ignores_fail_with_how_to_add_them(tmp_path, capsys):
    git_app(tmp_path, "*.log\n.DS_Store\n")
    (tmp_path / "knowledge" / ".DS_Store").write_bytes(b"\0")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ("FAIL  app/data/vpn.log is ignored by git, so git push leaves it out and the live app will not have it: "
            "add it anyway with git add -f app/data/vpn.log, or rename it (git check-ignore -v app/data/vpn.log "
            "shows the rule)") in out.splitlines()
    assert ".DS_Store" not in out
    subprocess.run(["git", "add", "-f", "data/vpn.log"], cwd=tmp_path, check=True)
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_ignored_knowledge_documents_are_reported_once_as_ignored(tmp_path, capsys):
    git_app(tmp_path, "knowledge/*.md\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "FAIL  app/knowledge/vpn.md is ignored by git" in out
    assert "has no .md documents" not in out


def test_mock_citing_a_passage_the_search_did_not_find_is_a_note_not_a_failure(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace('source: "[1]"', 'source: "[3]"'))
    code, out = run_check(tmp_path, capsys)
    assert code == 0 and "FAIL" not in out and "All checks passed" in out
    assert 'ok    triage: example "Spray" runs and renders' in out
    assert ('note  triage: example "Spray": mock cites "[3]", but a source must be only [n], one of [1] to [1]; '
            "this example's search numbers its passages, in the same order as the live app: [1] vpn.md (Contain); "
            "set each step's source in app/screens/triage.yaml examples[0] to the [n] of its passage (steps from "
            'one passage share its [n]) or "", like steps: [{step: "One action from that passage", source: "[1]"}]'
            ) in out.splitlines()


TWO_STEPS = ('        - {step: Block 203.0.113.45 at the VPN gateway, source: "SRC"}\n'
             '        - {step: Reset the password of the account that logged in, source: "SRC"}\n')


def test_two_steps_may_cite_the_same_passage(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace('        - {step: Block 203.0.113.45 at the VPN gateway, source: "[1]"}\n',
                                       TWO_STEPS.replace("SRC", "[1]")))
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_run_11_steps_citing_n_and_a_file_name_get_the_passage_numbering_once(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace('        - {step: Block 203.0.113.45 at the VPN gateway, source: "[1]"}\n',
                                       TWO_STEPS.replace("SRC", "[1] vpn.md")))
    code, out = run_check(tmp_path, capsys)
    line = next(line for line in out.splitlines() if line.startswith("note"))
    assert code == 0 and "FAIL" not in out and out.count("note") == 1
    assert line.startswith('note  triage: example "Spray": mock cites "[1] vpn.md", but a source must be only [n]')
    assert "[1] vpn.md (Contain);" in line and 'source: "[1]"' in line and "share its [n]" in line


def test_a_mock_with_no_passage_to_cite_is_told_to_leave_sources_empty():
    assert check.citation_fix("triage", 2, ["[2]", "[2]"], []) == (
        'mock cites "[2]" but the knowledge search finds no passage for this example; set every source in '
        'app/screens/triage.yaml examples[2] to ""')


def test_a_mock_with_json_in_a_text_block_is_told_to_write_plain_text(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace("text: Likely password spray with one compromised account.",
                                       "text: {verdict: reject, risk: 90}"))
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and "text must be text; make the mock in app/screens/triage.yaml examples[0] match the " \
                         "answer blocks; don't write JSON or fields in text, only plain text" in out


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


def test_hook_key_that_is_an_input_name_says_to_rename_only_the_hook_key(tmp_path, capsys):
    make_app(tmp_path)
    (tmp_path / "hooks.py").write_text(
        "def prepare(ctx):\n    return {'failed': ctx.inputs['logs'].count('FAIL'), 'alert': 'x', 'logs': 'y'}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ('FAIL  triage: example "Spray": app/hooks.py: prepare(ctx) returned alert, logs, which is already an '
            'input name; keep the inputs and examples in app/screens/triage.yaml as they are and rename only alert '
            'in what prepare(ctx) returns, for example to hook_alert, with {{ hook_alert }} in '
            'app/prompts/triage.md; a value prepare(ctx) returns needs no input or example value\n') in out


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


SPRAY_INPUTS = '    inputs: {alert: "212 failed VPN logins from 203.0.113.45", logs: data/vpn.log}\n'
LITERAL_NEWLINES = ("FAIL  app/screens/triage.yaml examples[0] (Spray) input alert has literal \\n instead of line "
                    "breaks, so the app sees one line: write it as a YAML block, alert: | with one line per field")


def with_example_inputs(tmp_path, inputs: str):
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace(SPRAY_INPUTS, inputs))


def test_textarea_example_with_literal_backslash_n_fails(tmp_path, capsys):
    make_app(tmp_path)
    with_example_inputs(tmp_path, "    inputs: {alert: 'Source: VPN gateway\\nFailed logins: 212\\nFrom: 203.0.113.45', "
                                  "logs: data/vpn.log}\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 1 and out.count("FAIL") == 1
    assert LITERAL_NEWLINES in out


def test_textarea_example_as_a_yaml_block_passes(tmp_path, capsys):
    make_app(tmp_path)
    with_example_inputs(tmp_path, "    inputs:\n      alert: |\n        Source: VPN gateway\n"
                                  "        Failed logins: 212\n        From: 203.0.113.45\n      logs: data/vpn.log\n")
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


@pytest.mark.parametrize("inputs", [
    "    inputs: {alert: 'The VPN parser split the log on \\n before counting', logs: data/vpn.log}\n",
    "    inputs:\n      alert: |\n        printf 'a\\nb\\nc'\n        212 failed VPN logins\n      logs: data/vpn.log\n",
])
def test_one_backslash_n_or_some_beside_real_line_breaks_pass(tmp_path, capsys, inputs):
    make_app(tmp_path)
    with_example_inputs(tmp_path, inputs)
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


def test_example_leaving_a_required_select_empty_fails_and_an_optional_one_passes(tmp_path, capsys):
    make_app(tmp_path)
    s = tmp_path / "screens" / "triage.yaml"
    s.write_text(s.read_text().replace(
        "  - {name: logs, type: file, optional: true}\n",
        "  - {name: logs, type: file, optional: true}\n"
        "  - {name: client, type: select, label: Client, options: [CL-1001, CL-1002]}\n"))
    (tmp_path / "prompts" / "triage.md").write_text(PROMPT + "\n{% if client %}Client: {{ client }}{% endif %}")
    code, out = run_check(tmp_path, capsys)
    assert code == 1
    assert ('FAIL  triage: example "Spray": Client is required; add client: to the inputs of '
            'app/screens/triage.yaml examples[0], or give that input optional: true') in out
    s.write_text(s.read_text().replace("label: Client,", "label: Client, optional: true,"))
    code, out = run_check(tmp_path, capsys)
    assert code == 0, out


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
        return 200, {"mocked": True, "answer": {"text": "Mock answer for this example screen."}}
    return fetch


def test_smoke_runs_an_example(tmp_path, capsys):
    tc = TestClient(create_app(make_app(tmp_path)))

    def fetch(method, url, body=None, timeout=None):
        r = tc.request(method, url.replace("https://app.example", ""), json=body)
        return r.status_code, r.json()

    code = smoke.main(url="https://app.example", fetch=fetch, env={})
    out = capsys.readouterr().out
    assert code == 0, out
    line = next(line for line in out.splitlines() if line.startswith("ok"))
    assert "triage" in line and "Spray" in line and "mock" in line and '"Likely password spray' in line
    assert "\n1 example, 1 ok\n" in out


def test_smoke_runs_every_example_unless_smoke_first(capsys):
    screens = [{"name": "a", "examples": ["A1", "A2", "A3"]}, {"name": "b", "examples": ["B1"]}]
    calls = []
    for env in ({}, {"SMOKE_ALL": "1"}):
        calls.clear()
        assert smoke.main(url="https://x.example.com", fetch=recording_fetch(screens, calls), env=env) == 0
        runs = [(u.split("/")[-2], b["example"]) for u, b, _ in calls if u.endswith("/run")]
        assert runs == [("a", 0), ("a", 1), ("a", 2), ("b", 0)]
        out = capsys.readouterr().out
        assert "\n4 examples, 4 ok\n" in out and "SMOKE_FIRST" not in out
    assert calls[0] == ("https://x.example.com/api/version", None, 5.0)
    calls.clear()
    assert smoke.main(url="https://x.example.com", fetch=recording_fetch(screens, calls),
                      env={"SMOKE_FIRST": "1"}) == 0
    assert [(u.split("/")[-2], b) for u, b, _ in calls if u.endswith("/run")] == [
        ("a", {"example": 0}), ("b", {"example": 0})]
    out = capsys.readouterr().out
    assert "\n2 examples, 2 ok\n" in out
    assert "Ran the first example of each screen (SMOKE_FIRST=1); make smoke without it runs the other 2 too." in out


def test_smoke_prints_each_answers_scores_and_the_start_of_its_first_text_block(capsys):
    verdict = "Reject: the limit price 81,250.00 is 25.0 percent above the last price 65,000.00 from " \
              "Crypto.com Exchange at 09:30 UTC."
    answers = [{"risk": {"value": 88, "label": "High"}, "assessment": verdict, "steps": [{"step": "Block it"}]},
               {"risk": {"value": 12, "label": "Low"}, "assessment": "Release:\n  within limits for this client."}]

    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/screens"):
            return 200, [{"name": "review", "examples": ["TKT-4-0401 fat finger", "TKT-4-0403 normal"]}]
        if url.endswith("/run"):
            return 200, {"answer": answers[body["example"]], "mocked": False, "tier": "fast",
                         "model": "nemotron-nano-8b", "timings": {"model_ms": 3900}}
        return 200, {}

    assert smoke.main(url="https://x", fetch=fetch, env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok    review         TKT-4-0401 fat finger           ")
    assert lines[0].endswith('fast model 3.90 s  nemotron-nano-8b  risk 88  "Reject: the limit price 81,250.00 '
                             'is 25.0 percent above the last price 65,000..."')
    assert lines[1] == "  steps 1: no source"
    assert lines[2].endswith('risk 12  "Release: within limits for this client."')
    assert lines[-1] == "2 examples, 2 ok"
    assert smoke.preview({"text": "a" * 200}) == '"' + "a" * 77 + '..."'
    assert smoke.preview(None) == "" and smoke.preview({"steps": []}) == ""


def test_smoke_prints_each_checklists_step_count_and_the_file_each_step_cites(capsys):
    answer = {"risk": {"value": 85, "label": "High"}, "assessment": "Reject: the desk does not trade this instrument.",
              "steps": [{"step": "Check the price", "source": "[1]"},
                        {"step": "Block the order", "source": " [3] "},
                        {"step": "Call compliance", "source": "[9]"},
                        {"step": "Log it", "source": "order-limits.md"},
                        {"step": "Tell the trader"}],
              "rows": [{"field": "price"}]}
    sources = [{"n": 1, "source": "price-checks.md", "heading": "Check"},
               {"n": 2, "source": "order-limits.md", "heading": "Action"},
               {"n": 3, "source": "restricted-and-identity.md", "heading": "Action"}]

    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/screens"):
            return 200, [{"name": "review", "examples": ["TKT-4-0401 fat finger"]}]
        if url.endswith("/run"):
            return 200, {"answer": answer, "sources": sources, "mocked": False, "tier": "fast",
                         "model": "m", "timings": {"model_ms": 1000}}
        return 200, {}

    assert smoke.main(url="https://x", fetch=fetch, env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok    review         TKT-4-0401 fat finger")
    assert lines[1] == ('  steps 5: [1] price-checks.md, [3] restricted-and-identity.md, [9] (not listed), '
                        '"order-limits.md" (not [n]), no source')
    assert lines[2] == "  note: 1 step cites a source in steps that is not [n]"
    assert len(lines) == 5 and lines[-1] == "1 example, 1 ok"
    answer["steps"][3]["source"] = "[2]"
    assert smoke.main(url="https://x", fetch=fetch, env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok    review         TKT-4-0401 fat finger")
    assert lines[1] == ('  steps 5: [1] price-checks.md, [3] restricted-and-identity.md, [9] (not listed), '
                        '[2] order-limits.md, no source')
    assert smoke.checklists(None, None) == [] and smoke.checklists({"steps": []}, sources) == []


def answer_fetch(answer, sources=(), status=200):
    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/screens"):
            return 200, [{"name": "review", "examples": ["TKT-4-0402 over limit"]}]
        if url.endswith("/run"):
            if status != 200:
                return status, answer
            return 200, {"answer": answer, "sources": list(sources), "mocked": False, "tier": "fast",
                         "model": "m", "timings": {"model_ms": 1000}}
        return 200, {}
    return fetch


WHERE = f"FAIL  {'review':<14} {'TKT-4-0402 over limit':<30} "
OK = f"ok    {'review':<14} {'TKT-4-0402 over limit':<30} "
REASONS = "Hold: the order value is three times the client's maximum order size."


def notes_run(capsys, answer, sources=()):
    """make smoke on one answer: exit code 0, one ok line, and the lines after it up to the summary."""
    assert smoke.main(url="https://x", fetch=answer_fetch(answer, sources), env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith(OK) and lines[-2:] == ["", "1 example, 1 ok"], lines
    return lines[0], lines[1:-2]


@pytest.mark.parametrize("text,size", [("hold", "is only 1 word"), ("Reject.", "is only 1 word"),
                                       ("Hold: over the limit.", "is only 4 words"), ("  ", "is empty")])
def test_smoke_notes_an_answer_that_is_only_the_verdict_word_and_still_passes(capsys, text, size):
    _, after = notes_run(capsys, {"risk": {"value": 60, "label": "Medium"}, "assessment": text})
    assert after == [f"  note: the assessment text {size}"]


def test_smoke_notes_steps_whose_source_is_not_a_passage_label(capsys):
    steps = [{"step": "Hold the order for a limit review", "source": "1"},
             {"step": "Ask the client to split the order", "source": "2"},
             {"step": "Record the hold in the desk log", "source": "4"}]
    sources = [{"n": 1, "source": "order-limits.md", "heading": "Action"}]
    _, after = notes_run(capsys, {"assessment": REASONS, "steps": steps}, sources)
    assert after == ['  steps 3: "1" (not [n]), "2" (not [n]), "4" (not [n])',
                     "  note: 3 steps cite a source in steps that is not [n]"]


@pytest.mark.parametrize("step", ["order-limits.md", "[1]", "3", "2. price-checks.md [1]", "[1] order-limits"])
def test_smoke_notes_a_step_that_is_only_a_citation_number_or_file_name(capsys, step):
    answer = {"assessment": REASONS, "steps": [{"step": "Hold the order for a limit review", "source": "[1]"},
                                               {"step": step, "source": "[1]"}]}
    sources = [{"n": 1, "source": "order-limits.md", "heading": "Action"}]
    _, after = notes_run(capsys, answer, sources)
    assert after == ["  steps 2: [1] order-limits.md, [1] order-limits.md",
                     "  note: 1 step says nothing in steps beyond a number, citation or file name"]


@pytest.mark.parametrize("error", ["the answer did not fit the screen: assessment must be text",
                                   "the fast model did not return JSON (412 characters): {\"assessment\": \"\\* Hold"])
def test_smoke_fails_a_live_answer_that_is_not_plain_text_and_says_what_to_tell_the_prompt(capsys, error):
    assert smoke.main(url="https://x", fetch=answer_fetch({"error": error}, status=422), env={}) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"{WHERE}{error}; tell the prompt to answer in plain sentences without markdown or backslashes; never "
        f"change the examples", "", "1 example, 0 ok, 1 failed"]


def test_smoke_fails_other_run_errors_as_they_are(capsys):
    error = "the answer did not fit the screen: issues must be a list of rows, each with Check, Result"
    assert smoke.main(url="https://x", fetch=answer_fetch({"error": error}, status=422), env={}) == 1
    assert capsys.readouterr().out.splitlines()[0] == f"{WHERE}{error}"
    errored = answer_fetch(None)

    def fetch(method, url, body=None, timeout=None):
        return (200, {"error": "the fast model is unreachable"}) if url.endswith("/run") else errored(method, url)
    assert smoke.main(url="https://x", fetch=fetch, env={}) == 1
    assert capsys.readouterr().out.splitlines()[0] == f"{WHERE}the fast model is unreachable"
    assert smoke.main(url="https://x", fetch=answer_fetch({}, status=502), env={}) == 1
    assert capsys.readouterr().out.splitlines()[0] == f"{WHERE}HTTP 502"


@pytest.mark.parametrize("answer", [{}, {"assessment": "  ", "steps": []}, None, {"assessment": ""}])
def test_smoke_fails_an_empty_answer(capsys, answer):
    assert smoke.main(url="https://x", fetch=answer_fetch(answer), env={}) == 1
    assert capsys.readouterr().out.splitlines() == [f"{WHERE}the answer is empty", "", "1 example, 0 ok, 1 failed"]


@pytest.mark.parametrize("text", ['{"verdict": "reject", "reasons": "limit far from the price", "risk": 90}',
                                  ' [{"reason": "over the limit"}] '])
def test_smoke_notes_a_text_block_that_holds_json(capsys, text):
    _, after = notes_run(capsys, {"assessment": text})
    assert after == ["  note: the assessment text is JSON"]


@pytest.mark.parametrize("text", ["[1] Reject: the limit is 25 percent above the saved price.",
                                  "{{ desk_verdict }} then the reasons and the desk risk",
                                  "Hold: the value {is} three times the client's maximum."])
def test_smoke_passes_explained_text_and_steps_that_share_a_citation(capsys, text):
    answer = {"assessment": text,
              "steps": [{"step": "Reject the order and ask the trader to re-enter the limit", "source": "[1]"},
                        {"step": "Tell the desk head about the fat finger", "source": "[1]"},
                        {"step": "Escalate", "source": ""}]}
    sources = [{"n": 1, "source": "price-checks.md", "heading": "Action"}]
    assert smoke.main(url="https://x", fetch=answer_fetch(answer, sources), env={}) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "note:" not in out


def test_smoke_notes_never_print_the_answer_values(capsys):
    answer = {"assessment": "DE25 6835 2481", "steps": [{"step": "512-48-7392", "source": "[1]"}]}
    _, after = notes_run(capsys, answer, [{"n": 1, "source": "a.md"}])
    notes = [line for line in after if line.startswith("  note:")]
    assert len(notes) == 2 and not any("DE25" in n or "512-48" in n for n in notes)


@pytest.mark.parametrize("app", ["examples/alert-triage/app", "examples/netconf-guard/app", "app"])
def test_no_shipped_example_answer_gets_a_note(app, capsys):
    tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(ROOT / app), "LLM_MOCK": "1"})))
    for screen in tc.get("/api/screens").json():
        for i, _ in enumerate(screen["examples"]):
            body = tc.post(f"/api/screens/{screen['name']}/run", json={"example": i}).json()
            assert smoke.answer_notes(body["answer"], body["sources"]) == [], (app, screen["name"], i)
    assert smoke.main(url="https://app.example", fetch=client_fetch(tc), env={}, app_dir=ROOT / app) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "note:" not in out


def test_smoke_shows_the_steps_and_cited_files_of_a_real_app_run(tmp_path, capsys):
    tc = TestClient(create_app(make_app(tmp_path)))

    def fetch(method, url, body=None, timeout=None):
        r = tc.request(method, url.replace("https://app.example", ""), json=body)
        return r.status_code, r.json()

    assert smoke.main(url="https://app.example", fetch=fetch, env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok    triage") and lines[1] == "  checklist 1: [1] vpn.md"
    assert lines[-1] == "1 example, 1 ok"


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

    assert smoke.main(url="https://x", fetch=fetch, env={}) == 1
    out = capsys.readouterr().out
    assert "the smart model is unreachable" in out and "no answer within 150 s" in out
    assert out.endswith("\n2 examples, 0 ok, 2 failed\n")


def test_smoke_reports_why_the_app_did_not_load_instead_of_no_screens(tmp_path, capsys):
    settings = make_app(tmp_path)
    shutil.rmtree(tmp_path / "knowledge")
    tc = TestClient(create_app(settings))
    calls = []

    def fetch(method, url, body=None, timeout=None):
        calls.append(url)
        r = tc.request(method, url.replace("https://app.example", ""), json=body)
        return r.status_code, r.json()

    assert smoke.main(url="https://app.example", fetch=fetch, env={}) == 1
    assert capsys.readouterr().out == (
        "make smoke: the app did not load: app/screens/triage.yaml has knowledge: knowledge/ but app/knowledge/ is "
        "missing: create app/knowledge/ with at least one .md document, or remove the knowledge line\n")
    assert calls == ["https://app.example/api/version"]


def test_smoke_joins_a_multi_line_config_error_into_one_line(capsys):
    def fetch(method, url, body=None, timeout=None):
        return 200, {"commit": "abc", "config_error": "app/app.yaml: name is missing\napp/screens/a.yaml is missing"}
    assert smoke.main(url="https://x", fetch=fetch, env={}) == 1
    assert capsys.readouterr().out == ("make smoke: the app did not load: app/app.yaml: name is missing; "
                                       "app/screens/a.yaml is missing\n")


def test_smoke_on_an_app_that_loaded_with_no_screens_says_so(capsys):
    assert smoke.main(url="https://x", fetch=recording_fetch([], []), env={}) == 1
    assert capsys.readouterr().out == "The app has no screens yet.\n"


def test_api_screens_lists_examples(tmp_path):
    tc = TestClient(create_app(make_app(tmp_path)))
    assert tc.get("/api/screens").json() == [{"name": "triage", "title": "Triage an alert", "examples": ["Spray"]}]


def echo_app(tmp_path, alert_lines: str, mock_text: str):
    make_app(tmp_path)
    (tmp_path / "screens" / "triage.yaml").write_text(SCREEN.replace(
        'inputs: {alert: "212 failed VPN logins from 203.0.113.45", logs: data/vpn.log}',
        "inputs:\n      alert: |\n        212 failed VPN logins for j.ortiz\n"
        + "".join(f"        {line}\n" for line in alert_lines.splitlines()) + "      logs: data/vpn.log").replace(
        "Likely password spray with one compromised account.", mock_text))
    return TestClient(create_app(Settings.from_env({"APP_DIR": str(tmp_path), "LLM_MOCK": "1"})))


def client_fetch(tc):
    def fetch(method, url, body=None, timeout=None):
        r = tc.request(method, url.replace("https://app.example", ""), json=body)
        return r.status_code, r.json()
    return fetch


def test_smoke_notes_an_answer_that_repeats_identifiers_from_its_inputs_and_never_prints_them(tmp_path, capsys):
    tc = echo_app(tmp_path, "DOB: 1979-11-02\nIBAN: DE25 6835 2481 0731 9462 05",
                  "Likely password spray on j.ortiz, born 1979-11-02, IBAN DE256835 24810731946205.")
    assert smoke.main(url="https://app.example", fetch=client_fetch(tc), env={}, app_dir=tmp_path) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].startswith("ok    triage         Spray") and lines[0].endswith("mock answer (LLM_MOCK=1 on the server)")
    assert "  note: the answer repeats the date of birth and IBAN from the inputs" in lines
    assert "1979-11-02" not in out and "DE25" not in out
    assert out.endswith("\n1 example, 1 ok\n")


def test_smoke_finds_a_repeated_identifier_in_an_answer_from_an_app_image_that_predates_the_check(tmp_path, capsys):
    echo_app(tmp_path, "National ID: 512-48-7392", "Likely password spray.")

    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/screens"):
            return 200, [{"name": "triage", "title": "Triage an alert", "examples": ["Spray"]}]
        if url.endswith("/run"):
            return 200, {"answer": {"text": "Spray by the holder of 512-48- 7392", "checklist": []}, "sources": [],
                         "mocked": False, "tier": "smart", "model": "m", "timings": {"model_ms": 900}}
        return 200, {"commit": "abc"}

    assert smoke.main(url="https://app.example", fetch=fetch, env={"APP_DIR": str(tmp_path)}) == 0
    out = capsys.readouterr().out
    assert "  note: the answer repeats the national ID from the inputs\n" in out
    assert "512" not in out


@pytest.mark.parametrize("breakage", ["no screen file", "broken yaml", "other example label", "no app folder"])
def test_smoke_skips_the_identifier_check_when_it_cannot_read_the_example(tmp_path, capsys, breakage):
    tc = echo_app(tmp_path, "IBAN: DE25 6835 2481 0731 9462 05", "Spray to DE25 6835 2481 0731 9462 05.")
    app_dir = tmp_path
    if breakage == "no screen file":
        app_dir = tmp_path / "copy"
        shutil.copytree(tmp_path, app_dir)
        (app_dir / "screens" / "triage.yaml").unlink()
    elif breakage == "broken yaml":
        app_dir = tmp_path / "copy"
        shutil.copytree(tmp_path, app_dir)
        (app_dir / "screens" / "triage.yaml").write_text("examples: [unclosed\n")
    elif breakage == "other example label":
        app_dir = tmp_path / "copy"
        shutil.copytree(tmp_path, app_dir)
        path = app_dir / "screens" / "triage.yaml"
        path.write_text(path.read_text().replace("label: Spray", "label: Renamed"))
    else:
        app_dir = tmp_path / "missing"
    assert smoke.main(url="https://app.example", fetch=client_fetch(tc), env={}, app_dir=app_dir) == 0
    assert "repeats" not in capsys.readouterr().out


@pytest.mark.parametrize("line,label", [
    ("Date of birth: 1991-03-14", "date of birth"), ("dob = 14/03/1991", "date of birth"),
    ("National ID: 512-48-7392", "national ID"), ("SSN: 512 48 7392", "national ID"),
    ("NI number: QQ123456C", "national ID"), ("IBAN: DE25 6835 2481 0731 9462 05", "IBAN"),
    ("Passport no.: X1234567", "passport number"), ("ACCOUNT NUMBER: 0012-3456-78", "account number"),
])
def test_identifiers_on_labelled_lines_are_found_case_insensitively_ignoring_whitespace(line, label):
    value = line.split(":" if ":" in line else "=", 1)[1]
    answer = {"text": f"Hold: the value is {' '.join(value.split()).replace(' ', '  ')}."}
    assert identifiers.repeated({"ticket": f"Ticket ID: TKT-04-0402\n{line}\n"}, answer) == [label]
    assert identifiers.repeated({"ticket": f"Ticket ID: TKT-04-0402\n{line}\n"}, {"text": "Hold: it is present."}) == []


def test_an_unlabelled_iban_is_found_and_values_without_a_digit_are_not():
    inputs = {"note": "Pay to DE25 6835 2481 0731 9462 05 today", "card": "Date of birth: on file\nIBAN: redacted"}
    assert identifiers.repeated(inputs, {"steps": [{"step": "Check DE25683524810731946205", "source": ""}]}) == ["IBAN"]
    assert identifiers.repeated(inputs, {"text": "Date of birth on file, IBAN redacted."}) == []


@pytest.mark.parametrize("app", ["examples/alert-triage/app", "examples/netconf-guard/app", "app"])
def test_no_shipped_example_answer_repeats_an_identifier(app, capsys):
    tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(ROOT / app), "LLM_MOCK": "1"})))
    for screen in tc.get("/api/screens").json():
        for i, label in enumerate(screen["examples"]):
            inputs = smoke.example_inputs(ROOT / app, screen["name"], i, label)
            assert inputs, (app, screen["name"], i)
            body = tc.post(f"/api/screens/{screen['name']}/run", json={"example": i}).json()
            assert identifiers.repeated(inputs, body["answer"]) == [], (app, screen["name"], i)
    assert smoke.main(url="https://app.example", fetch=client_fetch(tc), env={}, app_dir=ROOT / app) == 0
    assert "repeats" not in capsys.readouterr().out


@pytest.mark.parametrize("name", ["ticket-0401-fat-finger.txt", "ticket-0402-over-limit.txt",
                                  "ticket-0403-normal.txt"])
def test_trade_tickets_are_flagged_only_when_the_answer_echoes_their_identifiers(name):
    text = (ROOT / "catalog" / "trade-ticket-check" / "data" / name).read_text().replace("<team>", "04")
    text = text.replace("National ID: on file", "National ID: 512-48-7392")
    text = text.replace("IBAN: on file", "IBAN: DE25 6835 2481 0731 9462 05")
    fields = dict(line.split(": ", 1) for line in text.splitlines())
    inputs = {"ticket": text, "client": fields["Client ID"]}
    clean = {"risk": {"value": 70, "label": "High"},
             "assessment": f"hold: {fields['Quantity']} {fields['Instrument']} {fields['Side']} for "
                           f"{fields['Client name']} ({fields['Client ID']}, {fields['Ticket ID']}); date of birth, "
                           f"national ID and IBAN are present.",
             "steps": [{"step": "Hold for a limit increase", "source": "[1]"}]}
    assert identifiers.repeated(inputs, clean) == []
    echo = {"assessment": f"hold: {fields['Date of birth']}, {fields['National ID']}, {fields['IBAN']}"}
    assert identifiers.repeated(inputs, echo) == ["date of birth", "national ID", "IBAN"]
