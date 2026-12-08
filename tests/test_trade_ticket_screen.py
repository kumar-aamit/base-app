import shutil

import pytest
import yaml
from fastapi.testclient import TestClient

from baseapp import check, identifiers, smoke
from baseapp.config import Settings
from baseapp.hookrunner import Ctx, load_hooks, run_prepare
from baseapp.main import create_app
from baseapp.screens import load_screen
from tests.test_trade_ticket_brief import BRIEFS, DATA, ROOT, TICKETS, ticket
from tests.test_trade_ticket_hook import RISK, app_with_prices, mid_prices

SCREEN = BRIEFS / "review.yaml"
APP_YAML = 'name: Trade Ticket Check\nmark: shield\nbrand: "#1D4ED8"\nsite: "Trading desk, on-site"\nscreens: [review]\n'
STEP_1_PROMPT = ("Held order ticket:\n{{ ticket }}\n{% if client %}Picked client: {{ client }}\n{% endif %}\n"
                 "Write assessment in plain sentences: release, hold or reject first, then the reasons. Say only "
                 "whether the date of birth, national ID and IBAN are present, never their values.\n")
STEP_2_PROMPT = ("Held order ticket:\n{{ ticket }}\n\nWrite assessment in plain sentences: the verdict "
                 "{{ desk_verdict }}, then {{ desk_reasons }}, then the desk risk {{ desk_risk }} out of 100.\n")
STEP_3A_PROMPT = STEP_2_PROMPT + "Fill risk with the value {{ desk_risk }} and a one-line label.\n"


def step_1_app(path):
    """app/ as step 1 builds it: the shipped screen and data copied unchanged, app.yaml and a prompt written."""
    (path / "screens").mkdir(parents=True)
    (path / "prompts").mkdir()
    (path / "data").mkdir()
    shutil.copy(SCREEN, path / "screens" / "review.yaml")
    for name in ("clients.csv", "restricted.csv"):
        shutil.copy(DATA / name, path / "data" / name)
    (path / "app.yaml").write_text(APP_YAML)
    (path / "prompts" / "review.md").write_text(STEP_1_PROMPT)
    return path


def step_2_app(path):
    step_1_app(path)
    app_with_prices(path, mid_prices())
    shutil.copy(BRIEFS / "hooks.py", path / "hooks.py")
    (path / "prompts" / "review.md").write_text(STEP_2_PROMPT)
    return path


def step_3a_app(path):
    step_2_app(path)
    screen = path / "screens" / "review.yaml"
    text = screen.read_text()
    assert text.count("# knowledge: knowledge/") == 1 and text.count("  # - score: {key: risk") == 1
    screen.write_text(text.replace("# knowledge: knowledge/", "knowledge: knowledge/")
                      .replace("  # - score: {key: risk", "  - score: {key: risk"))
    (path / "knowledge").mkdir()
    (path / "knowledge" / "price-checks.md").write_text(
        "# Price checks\n\n## Check\nCompare a limit price with the saved price for the instrument.\n")
    (path / "prompts" / "review.md").write_text(STEP_3A_PROMPT)
    return path


def run_check(app, capsys):
    code = check.main(app_dir=app)
    return code, capsys.readouterr().out


def test_the_shipped_examples_are_the_catalog_tickets_byte_for_byte():
    examples = yaml.safe_load(SCREEN.read_text(encoding="utf-8"))["examples"]
    assert len(examples) == len(TICKETS)
    for example, name in zip(examples, TICKETS):
        shipped = (DATA / name).read_bytes()
        assert example["inputs"]["ticket"].encode("utf-8") == shipped, name
        assert example["inputs"]["client"] == ticket(name)["Client ID"]


def test_the_shipped_screen_is_a_review_screen_whose_text_block_clashes_with_no_hook_key():
    raw = yaml.safe_load(SCREEN.read_text(encoding="utf-8"))
    assert raw["layout"] == "review" and raw["model"] == "fast"
    assert [(i["name"], i["type"]) for i in raw["inputs"]] == [("ticket", "textarea"), ("client", "select")]
    assert raw["inputs"][1]["options"] == "data/clients.csv"
    assert raw["answer"] == [{"text": {"key": "assessment", "title": "Assessment"}}]
    assert "desk_verdict" not in SCREEN.read_text() and "desk_reasons" not in SCREEN.read_text()


def test_a_step_1_app_from_the_shipped_files_passes_make_check(tmp_path, capsys):
    code, out = run_check(step_1_app(tmp_path), capsys)
    assert code == 0 and "note" not in out, out
    assert out.count("runs and renders") == 3


def test_a_step_2_app_with_the_hook_and_prices_passes_and_gives_reject_hold_release(tmp_path, capsys):
    app = step_2_app(tmp_path)
    code, out = run_check(app, capsys)
    assert code == 0 and "note" not in out, out
    screen = load_screen(app, "review")
    verdicts = [run_prepare(load_hooks(app), Ctx(app_dir=app, inputs=dict(ex.inputs)))["desk_verdict"]
                for ex in screen.examples]
    assert verdicts == ["reject", "hold", "release"] == list(TICKETS.values())


def test_a_step_3a_app_only_uncomments_two_lines_and_its_mocks_already_carry_the_risk(tmp_path, capsys):
    app = step_3a_app(tmp_path)
    code, out = run_check(app, capsys)
    assert code == 0 and "note" not in out, out
    screen = load_screen(app, "review")
    assert [b.key for b in screen.answer] == ["risk", "assessment"] and screen.knowledge
    for ex, verdict in zip(screen.examples, TICKETS.values()):
        assert ex.mock["risk"]["value"] in RISK[verdict]
        assert run_prepare(load_hooks(app), Ctx(app_dir=app, inputs=dict(ex.inputs)))["desk_risk"] in RISK[verdict]


def test_the_shipped_mocks_start_with_the_verdict_never_repeat_pii_and_get_no_smoke_note(tmp_path):
    app = step_1_app(tmp_path)
    tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(app), "LLM_MOCK": "1"})))
    screen = load_screen(app, "review")
    for i, (ex, verdict) in enumerate(zip(screen.examples, TICKETS.values())):
        answer = tc.post("/api/screens/review/run", json={"example": i}).json()["answer"]
        assert answer["assessment"].lower().startswith(verdict)
        assert identifiers.repeated(dict(ex.inputs), answer) == []
        assert smoke.answer_notes(answer) == []


def test_skill_and_guide_say_smoke_notes_are_advice_and_results_come_from_its_output():
    skill = " ".join((ROOT / "skills" / "base-app" / "SKILL.md").read_text(encoding="utf-8").split())
    assert "make smoke notes are advice, not failures; once all examples are ok, stop and report." in skill
    assert "Report smoke results only after it has run and you have read its output; never predict them." in skill
    for doc in ("skills/base-app/SKILL.md", "GUIDE.md", "catalog/trade-ticket-check.md"):
        text = " ".join((ROOT / doc).read_text(encoding="utf-8").split())
        assert "It fails an answer that" not in text and "under 6 words" not in text, doc


@pytest.mark.parametrize("doc", ["GUIDE.md", "catalog/trade-ticket-check.md"])
def test_the_docs_name_the_shipped_screen(doc):
    assert "ready-made screen" in (ROOT / doc).read_text(encoding="utf-8")
