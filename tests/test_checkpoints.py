import asyncio
import csv
import filecmp
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from baseapp import check, identifiers, restore, smoke
from baseapp.config import Settings
from baseapp.hookrunner import Ctx, load_hooks, run_prepare
from baseapp.main import create_app
from baseapp.runner import load_runtime, run_screen
from baseapp.screens import load_screen
from tests.test_check_smoke import client_fetch
from tests.test_trade_ticket_brief import BRIEFS, DATA, ROOT, TICKETS
from tests.test_trade_ticket_hook import RISK

CHECKPOINTS = {name: ROOT / folder for name, (folder, _) in restore.CHECKPOINTS.items()}
TRADE = {"trade-ticket-1": "prompt-step-1.md", "trade-ticket-2": "prompt-step-2.md",
         "trade-ticket-3a": "prompt-step-3a.md"}
HOOK_KEYS = {"desk_verdict", "desk_reasons", "desk_risk"}
VERDICTS = list(TICKETS.values())


def files(folder):
    """Every file git would commit; loading hooks.py writes a __pycache__ that git ignores."""
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)


def same(a, b) -> bool:
    return a.read_bytes() == b.read_bytes()


def mock_runs(app):
    tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(app), "LLM_MOCK": "1"})))
    return tc, [tc.post("/api/screens/review/run", json={"example": i}).json() for i in range(len(TICKETS))]


def rendered_prompts(app) -> list[str]:
    rt = load_runtime(Settings.from_env({"APP_DIR": str(app), "LLM_MOCK": "1"}))

    async def run_all():
        async with httpx.AsyncClient() as client:
            return [(await run_screen(rt, rt.screens["review"], {}, i, client)).prompt for i in range(len(TICKETS))]
    return asyncio.run(run_all())


def test_restore_names_exactly_the_shipped_checkpoints():
    assert list(CHECKPOINTS) == ["netconf-guard", "trade-ticket-1", "trade-ticket-2", "trade-ticket-3a"]
    assert all((folder / "app.yaml").is_file() for folder in CHECKPOINTS.values())


@pytest.mark.parametrize("name", CHECKPOINTS)
def test_every_checkpoint_passes_make_check_with_no_note(name, capsys):
    code = check.main(app_dir=CHECKPOINTS[name])
    out = capsys.readouterr().out
    assert code == 0 and "FAIL" not in out and "note" not in out, out


@pytest.mark.parametrize("name", CHECKPOINTS)
def test_every_checkpoint_passes_smoke_against_the_mock_with_no_note(name, capsys):
    tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(CHECKPOINTS[name]), "LLM_MOCK": "1"})))
    assert smoke.main(url="https://app.example", fetch=client_fetch(tc), env={}, app_dir=CHECKPOINTS[name]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "note:" not in out and re.search(r"^(\d+) examples?, \1 ok$", out, re.M), out


def test_the_netconf_guard_checkpoint_is_the_starter_app_byte_for_byte():
    start, app = CHECKPOINTS["netconf-guard"], ROOT / "app"
    assert files(start) == files(app)
    assert all(same(start / rel, app / rel) for rel in files(app))


@pytest.mark.parametrize("name", TRADE)
def test_each_trade_checkpoint_is_built_only_from_the_shipped_files(name):
    folder = CHECKPOINTS[name]
    shipped = {"prompts/review.md": BRIEFS / TRADE[name], "data/clients.csv": DATA / "clients.csv",
               "data/restricted.csv": DATA / "restricted.csv"}
    if name != "trade-ticket-1":
        shipped["hooks.py"] = BRIEFS / "hooks.py"
    if name != "trade-ticket-3a":
        shipped["screens/review.yaml"] = BRIEFS / "review.yaml"
    for rel, source in shipped.items():
        assert same(folder / rel, source), rel
    expected = {"app.yaml", "data/prices.csv", *shipped} if name != "trade-ticket-1" else {"app.yaml", *shipped}
    if name == "trade-ticket-3a":
        expected |= {"screens/review.yaml"} | {f"knowledge/{p.name}" for p in (folder / "knowledge").glob("*.md")}
    assert set(files(folder)) == expected
    assert (folder / "app.yaml").read_text() == (
        'name: Trade Ticket Check\nmark: shield\nbrand: "#1D4ED8"\nsite: "Trading desk, on-site"\nscreens: [review]\n')


def test_the_step_3a_screen_only_uncomments_the_knowledge_and_risk_lines():
    shipped = (BRIEFS / "review.yaml").read_text().splitlines()
    step_3a = (CHECKPOINTS["trade-ticket-3a"] / "screens" / "review.yaml").read_text().splitlines()
    changed = [(a, b) for a, b in zip(shipped, step_3a) if a != b]
    assert len(shipped) == len(step_3a) and changed == [
        ("# knowledge: knowledge/", "knowledge: knowledge/"),
        ("  # - score: {key: risk, title: Risk, higher: worse}", "  - score: {key: risk, title: Risk, higher: worse}")]


@pytest.mark.parametrize("name", ["trade-ticket-2", "trade-ticket-3a"])
def test_the_price_snapshot_is_made_up_dated_and_marked_checkpoint(name):
    with (CHECKPOINTS[name] / "data" / "prices.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ["instrument", "last", "fetched_at", "source"]
        rows = list(reader)
    assert [r["instrument"] for r in rows] == ["BTC_USD", "ETH_USD", "SOL_USD", "XRP_USD"]
    assert all(r["source"] == "checkpoint" and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC", r["fetched_at"])
               and float(r["last"]) > 0 for r in rows)
    assert same(CHECKPOINTS["trade-ticket-2"] / "data" / "prices.csv", CHECKPOINTS[name] / "data" / "prices.csv")


def test_the_step_3a_policies_are_three_short_documents_in_the_brief_shape():
    docs = sorted((CHECKPOINTS["trade-ticket-3a"] / "knowledge").glob("*.md"))
    assert len(docs) == 3
    for doc in docs:
        text = doc.read_text()
        assert text.count("\n# ") + text.startswith("# ") == 1, doc.name
        assert re.findall(r"^## (.+)$", text, re.M) == ["When it applies", "Check", "Action", "Escalate"], doc.name
        assert len(text.splitlines()) <= 20 and "`" not in text and "http" not in text, doc.name
    limits = (CHECKPOINTS["trade-ticket-3a"] / "knowledge" / "order-limits.md").read_text()
    assert limits.split("## Check\n", 1)[1].split("\n\n", 1)[0].endswith("Source: desk brief")


@pytest.mark.parametrize("name", TRADE)
def test_each_trade_checkpoint_answers_reject_hold_release_with_reasons(name):
    app = CHECKPOINTS[name]
    _, runs = mock_runs(app)
    screen = load_screen(app, "review")
    for body, ex, verdict in zip(runs, screen.examples, VERDICTS):
        assessment = body["answer"]["assessment"]
        assert assessment.split(".")[0].lower() == verdict and len(assessment.split()) > 6, assessment
        assert identifiers.repeated(dict(ex.inputs), body["answer"]) == []
        assert smoke.answer_notes(body["answer"], body["sources"]) == []
        if name == "trade-ticket-3a":
            assert body["answer"]["risk"]["value"] in RISK[verdict] and body["sources"]
    if name != "trade-ticket-1":
        desk = [run_prepare(load_hooks(app), Ctx(app_dir=app, inputs=dict(ex.inputs))) for ex in screen.examples]
        assert [d["desk_verdict"] for d in desk] == VERDICTS
        assert all(d["desk_risk"] in RISK[v] for d, v in zip(desk, VERDICTS))
        assert all(len(d["desk_reasons"].split()) > 6 and "checkpoint" not in d["desk_reasons"] for d in desk)


@pytest.mark.parametrize("prompt", TRADE.values())
def test_each_shipped_prompt_asks_for_plain_sentences_that_start_with_the_verdict(prompt):
    text = (BRIEFS / prompt).read_text()
    flat = " ".join(text.split())
    assert "Write assessment as one string of" in flat and "plain sentences, at least 30 words" in flat
    assert "Never write JSON, a list, markdown, a heading or a backslash inside it." in flat
    assert "Sentence 1 is only the verdict word and a full stop" in flat
    assert "date of birth, national ID and IBAN are present on the ticket" in flat
    assert "Never write their values or any part of them." in flat
    assert "quoting the instrument, side, quantity and order type from the ticket" in flat
    assert "{{ ticket }}" in text and not {"`", "\\", "#", "**"} & set(re.findall(r"`|\\|#|\*\*", text))
    used = set(re.findall(r"\{\{ (\w+)", text))
    assert (used & HOOK_KEYS) == (set() if prompt == "prompt-step-1.md" else HOOK_KEYS)


@pytest.mark.parametrize("name", TRADE)
def test_each_rendered_prompt_names_the_desk_verdict_first_and_never_leaves_a_name_unfilled(name):
    prompts = rendered_prompts(CHECKPOINTS[name])
    for prompt, verdict in zip(prompts, VERDICTS):
        assert "{{" not in prompt and "{%" not in prompt
        if name != "trade-ticket-1":
            assert f"Desk verdict: {verdict}\n" in prompt
            assert f"the verdict word and a full stop: {verdict.capitalize()}." in prompt
    if name == "trade-ticket-3a":
        assert all("risk: value is exactly " in p and "Source passages" in p for p in prompts)


def test_restore_puts_each_checkpoint_in_app_exactly(tmp_path):
    for name, folder in CHECKPOINTS.items():
        app = tmp_path / name / "app"
        (app / "knowledge").mkdir(parents=True)
        (app / "knowledge" / "stray.md").write_text("# Stray\n")
        (app / "hooks.py").write_text("def prepare(ctx):\n    return {}\n")
        restore.replace_app(tmp_path / name, folder)
        compared = filecmp.dircmp(folder, app)
        assert files(app) == files(folder) and not compared.diff_files, name
