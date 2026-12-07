import re
from pathlib import Path

import jinja2
import jinja2.meta

from baseapp import check

STEP_3 = Path(__file__).resolve().parents[1] / "catalog" / "trade-ticket-check" / "step-3-shape.md"
HOOK_KEYS = {"ticket_checks", "desk_verdict", "desk_reasons", "desk_risk", "desk_risk_label", "check_rows"}
ROWS = ["Price against market", "Order value against limit", "Precision (step sizes and tradable)",
        "Instrument allowed", "Restricted list", "Client identity", "Price snapshot age"]

APP_YAML = """name: Trade Ticket Check
mark: circle-check
brand: "#14532D"
site: Trading desk, on-site
screens: [ticket]
"""

HOOKS = """ROWS = %r


def prepare(ctx):
    ticket = ctx.inputs["ticket"]
    verdict = "reject" if "0401" in ticket else "hold" if "0402" in ticket else "release"
    return {
        "ticket_checks": "Limit price: 58139.75, 25.00%% above the reference price 46511.80",
        "desk_verdict": verdict,
        "desk_reasons": "Limit price more than 10 percent from the reference: reject",
        "desk_risk": {"reject": 90, "hold": 50, "release": 10}[verdict],
        "desk_risk_label": {"reject": "Reject", "hold": "Hold for review", "release": "Release"}[verdict],
        "check_rows": "\\n".join(f"{row} | Pass | ok" for row in ROWS),
    }
""" % ROWS


def example(label, ticket, verdict, risk, risk_label):
    checks = "\n".join(f"        - {{Check: {row}, Result: Pass, Detail: ok}}" for row in ROWS)
    return f"""  - label: {label}
    inputs:
      client: CL-1003
      ticket: |
        Ticket ID: {ticket}
        Client ID: CL-1003
        Instrument: BTC_USD
    mock:
      risk: {{value: {risk}, label: "{risk_label}"}}
      assessment: "{verdict}. The limit price is checked against the reference price."
      checks:
{checks}
      steps:
        - {{step: "Ask the trader to confirm the limit price", source: "[1]"}}
"""


def brief_prompt() -> str:
    text = STEP_3.read_text(encoding="utf-8")
    block = re.search(r"```text\n(.*?)```", text, re.S)
    assert block, "step-3-shape.md has no ```text block with the prompt"
    return block.group(1)


def test_step_3_prompt_uses_every_name_the_hook_returns():
    used = jinja2.meta.find_undeclared_variables(jinja2.Environment().parse(brief_prompt()))
    assert used == HOOK_KEYS | {"site", "ticket", "client"}
    for key in HOOK_KEYS:
        assert f"`{key}`" in STEP_3.read_text(encoding="utf-8")


def test_step_3_prompt_renders_in_an_app_built_from_the_briefs(tmp_path, capsys):
    for d in ("screens", "prompts", "knowledge"):
        (tmp_path / d).mkdir()
    (tmp_path / "app.yaml").write_text(APP_YAML)
    (tmp_path / "hooks.py").write_text(HOOKS)
    (tmp_path / "prompts" / "ticket.md").write_text(brief_prompt())
    (tmp_path / "knowledge" / "price-checks.md").write_text(
        "# Desk policy: price checks\n\n## Action\nOver 10 percent from the reference price, reject the ticket "
        "and ask the trader to re-enter the limit price.\n")
    (tmp_path / "screens" / "ticket.yaml").write_text(
        "title: Check a held order\nlayout: review\nmodel: fast\n"
        "inputs:\n"
        "  - {name: ticket, type: textarea, label: Paste the order ticket}\n"
        "  - {name: client, type: select, label: Client, optional: true, options: [CL-1003, CL-1004]}\n"
        "knowledge: knowledge/\n"
        "answer:\n"
        "  - score: {key: risk, title: Risk, higher: worse}\n"
        "  - text: {key: assessment, title: Verdict}\n"
        "  - table: {key: checks, title: Checks, columns: [Check, Result, Detail]}\n"
        "  - checklist: {key: steps, title: Next steps}\n"
        "examples:\n"
        + example("Fat finger, buy 25% over market", "TKT-4-0401", "reject", 90, "Reject")
        + example("Over the client's limit", "TKT-4-0402", "hold", 50, "Hold for review")
        + example("Normal order, release", "TKT-4-0403", "release", 10, "Release"))
    code = check.main(app_dir=tmp_path)
    out = capsys.readouterr().out
    assert code == 0, out
    assert 'ok    ticket: example "Normal order, release" runs and renders' in out
