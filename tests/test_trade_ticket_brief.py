import re
import subprocess
import sys
import textwrap
from pathlib import Path

import jinja2
import jinja2.meta
import pytest
import yaml

from baseapp import check

BRIEFS = Path(__file__).resolve().parents[1] / "catalog" / "trade-ticket-check"
STEP_3A, STEP_3B = BRIEFS / "step-3a-policies.md", BRIEFS / "step-3b-checks.md"
KEYS_3A = {"ticket_checks", "desk_verdict", "desk_reasons", "desk_risk", "desk_risk_label"}
KEYS_3B = KEYS_3A

APP_YAML = """name: Trade Ticket Check
mark: circle-check
brand: "#14532D"
site: Trading desk, on-site
screens: [ticket]
"""

HOOKS = """def prepare(ctx):
    ticket = ctx.inputs["ticket"]
    verdict = "reject" if "0401" in ticket else "hold" if "0402" in ticket else "release"
    return {
        "ticket_checks": "Limit price: 58139.75, 25.00% above the reference price 46511.80",
        "desk_verdict": verdict,
        "desk_reasons": "limit 25.0% above the reference price 46511.80",
        "desk_risk": {"reject": 90, "hold": 50, "release": 10}[verdict],
        "desk_risk_label": {"reject": "Reject", "hold": "Hold for review", "release": "Release"}[verdict],
    }
"""


def blocks(path: Path, lang: str) -> list[str]:
    return re.findall(rf"```{lang}\n(.*?)```", path.read_text(encoding="utf-8"), re.S)


def answer_yaml(path: Path) -> str:
    found = [b for b in blocks(path, "yaml") if b.startswith("answer:")]
    assert len(found) == 1, f"{path.name} needs one ```yaml block that starts with answer:"
    return found[0]


def mock_yaml(path: Path) -> str:
    found = [b for b in blocks(path, "yaml") if b.lstrip().startswith("mock:")]
    assert len(found) == 1, f"{path.name} needs one ```yaml block with the mock"
    return textwrap.indent(textwrap.dedent(found[0]), "    ")


def prompt_text(path: Path) -> str:
    found = blocks(path, "text")
    assert len(found) == 1, f"{path.name} needs one ```text block with the prompt"
    return found[0]


@pytest.mark.parametrize("path, keys", [(STEP_3A, KEYS_3A), (STEP_3B, KEYS_3B)])
def test_step_3_prompts_use_exactly_the_names_the_hook_returns(path, keys):
    used = jinja2.meta.find_undeclared_variables(jinja2.Environment().parse(prompt_text(path)))
    assert used == keys | {"site", "ticket", "client"}
    if path == STEP_3A:
        for key in keys:
            assert f"`{key}`" in path.read_text(encoding="utf-8")


def test_step_3b_prompt_is_3a_with_three_parts_and_next_steps():
    a, b = prompt_text(STEP_3A), prompt_text(STEP_3B)
    head = a.replace("Answer in two parts.", "Answer in three parts.")
    assert head != a and b.startswith(head)
    tail = " ".join(b.removeprefix(head).split())
    assert tail.startswith("Next steps: at most three") and tail.endswith("Write only the steps, no notes.")
    assert "{{" not in tail


def test_step_3b_answer_is_3a_plus_the_checklist_only():
    a = yaml.safe_load(answer_yaml(STEP_3A))["answer"]
    b = yaml.safe_load(answer_yaml(STEP_3B))["answer"]
    assert a == [{"score": {"key": "risk", "title": "Risk", "higher": "worse"}},
                 {"text": {"key": "assessment", "title": "Verdict"}}]
    assert b == a + [{"checklist": {"key": "steps", "title": "Next steps"}}]
    mock_a = yaml.safe_load(textwrap.dedent(mock_yaml(STEP_3A)))["mock"]
    mock_b = yaml.safe_load(textwrap.dedent(mock_yaml(STEP_3B)))["mock"]
    assert {k: v for k, v in mock_b.items() if k != "steps"} == mock_a
    assert 1 <= len(mock_b["steps"]) <= 3
    assert all(re.fullmatch(r"\[\d+\]", s["source"]) for s in mock_b["steps"])


def test_step_3b_leaves_the_hook_alone_and_checks_the_pushed_commit():
    text = " ".join(STEP_3B.read_text(encoding="utf-8").split())
    assert "Do not change `hooks.py` and do not add new hook keys." in text
    assert "`git rev-parse HEAD`" in text and "SMOKE_ALL=1 make smoke" in text
    for gone in ("check_rows", "step_lines", "- table:"):
        assert gone not in text


def test_step_3a_command_prints_the_sol_usd_numbers(tmp_path):
    command = blocks(STEP_3A, "bash")
    assert len(command) == 1
    (tmp_path / "app" / "data").mkdir(parents=True)
    (tmp_path / "app" / "data" / "prices.csv").write_text(
        "instrument,last,best_bid,best_ask,high_24h,low_24h,fetched_at,source\n"
        "SOL_USD,61.12,61.12,61.13,62.96,60.08,2026-12-07T15:24:32Z,Crypto.com Exchange\n")
    (tmp_path / "app" / "data" / "instruments.csv").write_text(
        "instrument,price_tick_size,qty_tick_size,quantity_decimals,quote_decimals,tradable,fetched_at,source\n"
        "SOL_USD,0.01,0.001,3,2,true,2026-12-07T10:30:00Z,Crypto.com Exchange\n")
    code = command[0].strip().removeprefix("python3 -c ").strip('"')
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "SOL_USD last 61.12 price step 0.01 quantity step 0.001"


def example(label, ticket, mock):
    return f"""  - label: {label}
    inputs:
      client: CL-1003
      ticket: |
        Ticket ID: {ticket}
        Client ID: CL-1003
        Instrument: BTC_USD
{mock}"""


@pytest.mark.parametrize("path", [STEP_3A, STEP_3B])
def test_step_3_briefs_build_an_app_that_passes_make_check(tmp_path, capsys, path):
    for d in ("screens", "prompts", "knowledge"):
        (tmp_path / d).mkdir()
    (tmp_path / "app.yaml").write_text(APP_YAML)
    (tmp_path / "hooks.py").write_text(HOOKS)
    (tmp_path / "prompts" / "ticket.md").write_text(prompt_text(path))
    (tmp_path / "knowledge" / "price-checks.md").write_text(
        "# Desk policy: price checks\n\n## Action\nOver 10 percent from the reference price, reject the ticket "
        "and ask the trader to re-enter the limit price.\n")
    mock = mock_yaml(path)
    (tmp_path / "screens" / "ticket.yaml").write_text(
        "title: Check a held order\nlayout: review\nmodel: fast\n"
        "inputs:\n"
        "  - {name: ticket, type: textarea, label: Paste the order ticket}\n"
        "  - {name: client, type: select, label: Client, optional: true, options: [CL-1003, CL-1004]}\n"
        "knowledge: knowledge/\n"
        + answer_yaml(path)
        + "examples:\n"
        + example("Fat finger, buy 25% over market", "TKT-4-0401", mock)
        + example("Over the client's limit", "TKT-4-0402", mock)
        + example("Normal order, release", "TKT-4-0403", mock))
    code = check.main(app_dir=tmp_path)
    out = capsys.readouterr().out
    assert code == 0, out
    assert 'ok    ticket: example "Normal order, release" runs and renders' in out


def test_step_1_tickets_are_labelled_lines_with_no_note():
    examples = yaml.safe_load(blocks(BRIEFS / "step-1-build.md", "yaml")[0])["examples"]
    lines = [line for e in examples for line in e["inputs"]["ticket"].splitlines()]
    assert all(re.fullmatch(r"[A-Z][A-Za-z ]+: \S.*", line) for line in lines)
    assert not [line for line in lines if line.startswith("Note:")]
    assert "delete the `Note:` line" in STEP_3A.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", [STEP_3A, STEP_3B])
def test_step_3_briefs_say_mocks_cannot_fix_a_live_failure(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    assert "the mocks cannot fix it" in text and "after two tries, stop and report the exact error" in text
    assert "Never report success while a check fails." in text


def test_hold_risk_counts_the_desk_reasons_lines():
    text = " ".join(STEP_3A.read_text(encoding="utf-8").split())
    assert "hold 50 plus 10 for each `desk_reasons` line after the first, at most 79" in text
    assert "one hold reason is 50, two are 60" in text
