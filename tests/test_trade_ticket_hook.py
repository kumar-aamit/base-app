import shutil
import textwrap

import pytest

from baseapp import check, identifiers
from baseapp.hookrunner import Ctx, load_hooks, run_prepare
from tests.test_trade_ticket_brief import BRIEFS, DATA, PLAUSIBLE, TICKETS, ticket

HOOK = BRIEFS / "hooks.py"
RISK = {"reject": range(80, 101), "hold": range(30, 80), "release": range(0, 30)}
FETCHED = "2026-12-08 02:06 UTC"


def app_with_prices(path, prices: dict[str, float]):
    (path / "data").mkdir(parents=True, exist_ok=True)
    for name in ("clients.csv", "restricted.csv"):
        shutil.copy(DATA / name, path / "data" / name)
    rows = [f"{i},{p},{FETCHED},Crypto.com Exchange" for i, p in prices.items()]
    (path / "data" / "prices.csv").write_text("instrument,last,fetched_at,source\n" + "\n".join(rows) + "\n")
    return path


def mid_prices() -> dict[str, float]:
    return {i: round((low * high) ** 0.5, 2) for i, (low, high) in PLAUSIBLE.items()} | {"XRP_USD": 0.78}


def ticket_inputs(name, client=None):
    text = (DATA / name).read_text(encoding="utf-8").replace("<team>", "04")
    return {"ticket": text, "client": ticket(name)["Client ID"] if client is None else client}


def desk(app_dir, inputs):
    return run_prepare(load_hooks(BRIEFS), Ctx(app_dir=app_dir, inputs=inputs))


@pytest.mark.parametrize("name,expected", TICKETS.items())
@pytest.mark.parametrize("at", ["low", "mid", "high"])
def test_the_shipped_hook_gives_each_ticket_its_verdict_and_risk(tmp_path, name, expected, at):
    prices = mid_prices()
    if at != "mid":
        prices |= {i: bounds[0 if at == "low" else 1] for i, bounds in PLAUSIBLE.items()}
    out = desk(app_with_prices(tmp_path, prices), ticket_inputs(name))
    assert set(out) == {"desk_verdict", "desk_reasons", "desk_risk"}
    assert out["desk_verdict"] == expected, out
    assert out["desk_risk"] in RISK[expected], out


@pytest.mark.parametrize("name", TICKETS)
def test_desk_reasons_never_carry_a_personal_identifier(tmp_path, name):
    inputs = ticket_inputs(name)
    reasons = desk(app_with_prices(tmp_path, mid_prices()), inputs)["desk_reasons"]
    fields = ticket(name)
    for value in (fields["Date of birth"], fields["National ID"], fields["IBAN"]):
        assert identifiers.squash(value) not in identifiers.squash(reasons), reasons
    assert identifiers.repeated(inputs, {"assessment": reasons}) == []


def test_desk_reasons_quote_the_numbers_and_when_prices_were_fetched(tmp_path):
    app = app_with_prices(tmp_path, {"BTC_USD": 50000.0, "ETH_USD": 1500.0, "SOL_USD": 60.0})
    fat, over, normal = (desk(app, ticket_inputs(n))["desk_reasons"] for n in TICKETS)
    assert "250,000.00" in fat and "50,000.00" in fat and FETCHED in fat and "over 10%" in fat
    assert "90,000.00 USD" in over and "25,000.00 USD" in over and FETCHED in over
    assert "600.00 USD" in normal and FETCHED in normal


def test_an_empty_client_select_uses_the_ticket_client(tmp_path):
    app = app_with_prices(tmp_path, mid_prices())
    assert [desk(app, ticket_inputs(n, client=""))["desk_verdict"] for n in TICKETS] == list(TICKETS.values())


def test_a_picked_client_that_is_not_the_ticket_client_is_a_hold(tmp_path):
    out = desk(app_with_prices(tmp_path, mid_prices()), ticket_inputs("ticket-0403-normal.txt", client="CL-1001"))
    assert out["desk_verdict"] == "hold" and "CL-1001" in out["desk_reasons"]


def test_no_saved_prices_is_a_hold_not_an_error(tmp_path):
    app = app_with_prices(tmp_path, {})
    (app / "data" / "prices.csv").unlink()
    out = desk(app, ticket_inputs("ticket-0403-normal.txt"))
    assert out["desk_verdict"] == "hold" and "no saved SOL_USD price" in out["desk_reasons"]


SCREEN = """\
title: Trade Ticket Check
layout: review
model: fast
inputs:
  - {name: ticket, type: textarea, label: Paste the held order ticket}
  - {name: client, type: select, options: data/clients.csv, optional: true}
output: json
answer:
  - text: {key: assessment, title: Assessment}
examples:
"""
PROMPT = """Ticket:
{{ ticket }}
{% if client %}Picked client: {{ client }}{% endif %}
Desk verdict: {{ desk_verdict }}. Reasons: {{ desk_reasons }}. Desk risk: {{ desk_risk }} out of 100.
Start the answer with the desk verdict and explain it from the reasons. Say only whether the date of
birth, national ID and IBAN are present, never their values.
"""


def step_2_app(path, prompt=PROMPT):
    app_with_prices(path, mid_prices())
    for d in ("screens", "prompts"):
        (path / d).mkdir()
    (path / "app.yaml").write_text("name: Trade Ticket Check\nsite: Trading desk, on-site\nscreens: [check]\n")
    examples = ""
    for name, verdict in TICKETS.items():
        inputs = ticket_inputs(name)
        examples += (f"  - label: {name}\n    inputs:\n      ticket: |\n"
                     f"{textwrap.indent(inputs['ticket'], ' ' * 8)}"
                     f"      client: {inputs['client']}\n    mock: {{assessment: \"{verdict}, as the desk rules say\"}}\n")
    (path / "screens" / "check.yaml").write_text(SCREEN + examples)
    (path / "prompts" / "check.md").write_text(prompt)
    shutil.copy(HOOK, path / "hooks.py")
    return path


def test_make_check_accepts_the_copied_hook_unchanged(tmp_path, capsys):
    code = check.main(app_dir=step_2_app(tmp_path))
    out = capsys.readouterr().out
    assert code == 0, out
    assert "hooks.py" not in out.replace("app/hooks.py: the check", "")
    assert out.count("runs and renders") == 3


def test_a_prompt_without_desk_risk_fails_make_check(tmp_path, capsys):
    code = check.main(app_dir=step_2_app(tmp_path, PROMPT.replace(" Desk risk: {{ desk_risk }} out of 100.", "")))
    out = capsys.readouterr().out
    assert code == 1 and "never uses desk_risk from prepare(ctx)" in out
