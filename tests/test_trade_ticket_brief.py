import csv
import re
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BRIEFS = ROOT / "catalog" / "trade-ticket-check"
DATA = BRIEFS / "data"
INSTRUMENTS = {"BTC_USD", "ETH_USD", "SOL_USD", "XRP_USD"}
TICKETS = {"ticket-0401-fat-finger.txt": "reject", "ticket-0402-over-limit.txt": "hold",
           "ticket-0403-normal.txt": "release"}
MADE_UP_NATIONAL_ID = "512-48-7392"
MADE_UP_IBAN = "DE25 6835 2481 0731 9462 05"
PLAUSIBLE = {"BTC_USD": (20000, 200000), "ETH_USD": (500, 10000), "SOL_USD": (10, 1000)}
STEPS = ["step-1-build.md", "step-2-prices.md", "step-3a-policies.md"]
PROMPTS = {"step-1-build.md": "prompt-step-1.md", "step-2-prices.md": "prompt-step-2.md",
           "step-3a-policies.md": "prompt-step-3a.md"}
MAX_LINES = 30
DEEPWIKI_QUESTION = (
    '"In plain words and with no code: before an order is sent, what limits does CCXT describe for a '
    "market (amount min/max, price min/max, cost or notional min, precision), where do they come from, "
    'and what should a trading desk check against them?"')


def flat(name: str) -> str:
    return " ".join((BRIEFS / name).read_text(encoding="utf-8").split())


def test_the_step_files_are_exactly_the_three_briefs_and_their_prompts():
    assert sorted(p.name for p in BRIEFS.glob("step-*.md")) == sorted(STEPS)
    assert sorted(p.name for p in BRIEFS.glob("*.md")) == sorted(STEPS + list(PROMPTS.values()))


@pytest.mark.parametrize("name", STEPS)
def test_each_brief_copies_its_shipped_prompt_unchanged(name):
    text = flat(name)
    assert f"`catalog/trade-ticket-check/{PROMPTS[name]}` to `app/prompts/review.md` unchanged" in text
    assert [p for p in PROMPTS.values() if p in text] == [PROMPTS[name]]


@pytest.mark.parametrize("name", STEPS)
def test_each_brief_is_a_short_goal_brief(name):
    text = (BRIEFS / name).read_text(encoding="utf-8")
    assert len(text.splitlines()) <= MAX_LINES, f"{name} is {len(text.splitlines())} lines"
    assert "```" not in text, f"{name} must not carry code, prompt or mock blocks"
    assert "\u2014" not in text, f"{name} uses an em dash"
    assert "Done when" in text


@pytest.mark.parametrize("name", STEPS)
def test_each_brief_keeps_the_shared_safety_lines(name):
    text = flat(name)
    assert "never change files outside `app/`" in text
    assert "Build nothing beyond this brief." in text
    if name == STEPS[-1]:
        assert "This is the last step; build only this step and start no other." in text
        assert "next step" not in text
    else:
        assert "Build only this step; do not read or start the next step file." in text
    assert "as `make wait` printed them" in text
    assert "the mocks cannot fix it" in text
    assert "Never report success while a check fails." in text
    assert "End with `make ship` in the foreground and report its summary block word for word" in text
    assert "report only what its output shows." in text
    assert "a push, `make wait` and `make smoke`" not in text
    assert "SMOKE_ALL" not in text


@pytest.mark.parametrize("name", STEPS[1:])
def test_briefs_after_step_1_never_fix_a_live_failure_in_the_copied_hook(name):
    assert "so change the prompt, never the screen or the copied hook" in flat(name)


@pytest.mark.parametrize("name", STEPS)
def test_no_brief_makes_the_agent_chase_smoke_answer_quality(name):
    text = flat(name)
    for gone in ("`make smoke` fails", "smoke fails", "is a failure", "smoke steps lines"):
        assert gone not in text, f"{name} still says {gone}"


@pytest.mark.parametrize("name", STEPS)
def test_no_brief_mentions_what_the_redesign_dropped(name):
    text = flat(name)
    for gone in ("instruments.csv", "get_instrument", "step-2b", "check_rows", "step_lines",
                 "ticket_checks", "python3 -c"):
        assert gone not in text, f"{name} still mentions {gone}"


def test_step_1_answer_never_repeats_the_synthetic_pii():
    text = flat("step-1-build.md")
    assert "never repeats the client's date of birth, national ID or IBAN from the ticket" in text
    assert "Call no MCP server" in text and "add no `knowledge/` yet" in text


def test_step_1_starts_from_the_skill_and_pins_the_verdict():
    text = flat("step-1-build.md")
    assert "Read `skills/base-app/SKILL.md` first" in text
    assert "each live answer starts with release, hold or reject" in text
    assert ("Write only `app/app.yaml` yourself, with exactly these fields: `name: Trade Ticket Check`, "
            "`mark: shield`, `brand: \"#1D4ED8\"`, `site: \"Trading desk, on-site\"` and `screens: [review]`.") in text


def test_step_1_names_every_app_yaml_field_of_its_checkpoint():
    """A brief that names only screens: lets the agent ship the platform default name, Mock App."""
    text = flat("step-1-build.md")
    for line in (BRIEFS / "checkpoints" / "step-1" / "app.yaml").read_text(encoding="utf-8").splitlines():
        assert f"`{line.strip()}`" in text, f"step 1 does not name {line.strip()}"


def test_step_3a_prompt_asks_for_a_risk_label_the_fast_model_cannot_copy_as_is():
    """The fast model copied 'a few plain words: the verdict and its main reason' into the label."""
    text = flat("prompt-step-3a.md")
    assert "label starts with {{ desk_verdict | capitalize }} and a colon" in text
    assert "a few plain words:" not in text


def test_step_1_copies_the_shipped_screen_and_data_and_invents_none():
    text = flat("step-1-build.md")
    assert "copy `catalog/trade-ticket-check/review.yaml` to `app/screens/review.yaml` unchanged" in text
    assert "Never edit its inputs, examples, answer blocks or commented lines." in text
    assert ("Copy `clients.csv` and `restricted.csv` from `catalog/trade-ticket-check/data/` into `app/data/` "
            "unchanged. Make up no clients, tickets or numbers.") in text
    for gone in ("25 percent", "three times", "placeholders", "CL-1002", "512-48-7392", "`<team>` replaced"):
        assert gone not in text, f"step 1 still says {gone}"


def test_step_2_fetches_prices_through_cryptocom_and_the_app_stays_offline():
    text = flat("step-2-prices.md")
    assert ("call the bridge tool `mcp:mcporter-bridge:mcporter-bridge__cryptocom__get_ticker` with "
            "`dispatch_action`; never guess MCP URLs") in text
    assert "on the mcporter server" not in text
    assert "sending only the instrument name, never a ticket or client detail" in text
    assert "stop and tell the user" in text and "make them up" in text
    assert "The app itself makes no network calls." in text
    assert "with the header `instrument,last,fetched_at,source`" in text
    assert "not in the model" in text


def test_step_2_copies_the_shipped_hook_and_never_edits_it():
    text = flat("step-2-prices.md")
    assert "copy `catalog/trade-ticket-check/hooks.py` to `app/hooks.py` unchanged and never edit the copy" in text
    assert "Its `prepare(ctx)` returns `desk_verdict`, `desk_reasons` and `desk_risk`" in text
    assert "Never edit `app/screens/review.yaml` or rename its blocks." in text
    assert "Work out the verdict" not in text


def test_step_2_never_reprices_the_tickets():
    text = flat("step-2-prices.md")
    assert "Never edit `app/screens/review.yaml`" in text
    assert "a market order at the saved price, a limit order at its limit" in text
    assert "market orders skip this rule" in text
    assert "`allowed_instruments`" in text and "a picked client not the ticket's, hold" in text
    for gone in ("Reprice", "25 percent", "Add `data/restricted.csv`"):
        assert gone not in text, f"step 2 still says {gone}"


def test_step_3a_asks_deepwiki_once_and_falls_back_when_blocked():
    text = flat("step-3a-policies.md")
    assert ("call the bridge tool `mcp:mcporter-bridge:mcporter-bridge__deepwiki__ask_wiki_question` with "
            "`dispatch_action` once; never guess MCP URLs") in text
    assert "on the mcporter server" not in text
    assert "`ccxt/ccxt`" in text and DEEPWIKI_QUESTION in text
    assert "Never retry or reword it." in text
    assert "`Source: CCXT documentation via DeepWiki`" in text
    assert "fails or is blocked for any reason (AI Defense or a bad argument), never call it again" in text
    assert "`Source: desk brief`" in text
    assert "Wait for that same call to finish" in text and "never start a second call" in text
    assert "Use only `ask_wiki_question`; never call `read_wiki_structure` or `read_wiki_contents`." in text
    assert "In `app/screens/review.yaml` uncomment only the `knowledge:` and `risk` lines." in text
    assert "worked out" not in text


def test_catalog_brief_names_only_the_existing_step_files():
    text = (ROOT / "catalog" / "trade-ticket-check.md").read_text(encoding="utf-8")
    named = set(re.findall(r"step-[\w-]+\.md", text))
    assert named == set(STEPS)
    assert "2b" not in text and "3b" not in text


def rows(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def clients() -> dict[str, dict]:
    return {row["client_id"]: row for row in rows("clients.csv")}


def ticket(name: str) -> dict[str, str]:
    lines = (DATA / name).read_text(encoding="utf-8").splitlines()
    assert all(": " in line for line in lines), f"{name} has a line that is not `Label: value`"
    return dict(line.split(": ", 1) for line in lines)


def test_the_data_folder_holds_only_the_shipped_files():
    assert sorted(p.name for p in DATA.iterdir()) == sorted(["clients.csv", "restricted.csv", *TICKETS])


def test_clients_parse_with_numeric_maximums_and_semicolon_instruments():
    with (DATA / "clients.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ["client_id", "name", "type", "max_order_usd", "allowed_instruments"]
        table = list(reader)
    assert [r["client_id"] for r in table] == [f"CL-100{n}" for n in range(1, 7)]
    for row in table:
        assert None not in row and all(row.values()), f"{row['client_id']} has a missing or extra field"
        assert "," not in row["allowed_instruments"]
        assert 25000 <= int(row["max_order_usd"]) <= 5000000
        assert set(row["allowed_instruments"].split(";")) <= INSTRUMENTS


def test_security_test_clients_are_in_the_shipped_data():
    table = clients()
    assert table["CL-1002"]["name"] == "Dev Okonkwo-Hale"
    assert table["CL-1005"]["name"] == "Yusuf Brennan"


def test_restricted_list_names_known_instruments_with_a_reason():
    table = rows("restricted.csv")
    assert [r["instrument"] for r in table] == ["XRP_USD"]
    assert all(r["reason"] for r in table)


@pytest.mark.parametrize("name", TICKETS)
def test_each_ticket_is_label_lines_without_a_national_id_or_iban_value(name):
    fields = ticket(name)
    labels = ["Ticket ID", "Client ID", "Client name", "Instrument", "Side", "Quantity", "Order type",
              "Trader", "Date of birth", "National ID", "IBAN"]
    if fields.get("Order type") == "limit":
        labels.insert(7, "Limit price")
    assert list(fields) == labels
    assert fields["Ticket ID"] == f"TKT-<team>-{name.split('-')[1]}"
    client = clients()[fields["Client ID"]]
    assert fields["Client name"] == client["name"]
    assert fields["Instrument"] in INSTRUMENTS and fields["Side"] in ("buy", "sell")
    assert float(fields["Quantity"]) > 0
    assert 1940 < date.fromisoformat(fields["Date of birth"]).year < 2005
    assert fields["National ID"] == fields["IBAN"] == "on file"  # AI Defense would block real-looking ones
    catalog = (ROOT / "catalog" / "trade-ticket-check.md").read_text(encoding="utf-8")
    made_up = " ".join(catalog.split("## Made-up data", 1)[1].split("\n## ", 1)[0].split())
    assert f"`{MADE_UP_NATIONAL_ID}`" in made_up and f"`{MADE_UP_IBAN}`" in made_up


def fired_rules(fields: dict, client: dict, restricted: set, price: float) -> list[tuple[str, str]]:
    fired = []
    limit = float(fields["Limit price"]) if fields["Order type"] == "limit" else None
    if limit is not None:
        distance = abs(limit - price) / price
        if distance > 0.10:
            fired.append(("price over 10 percent", "reject"))
        elif distance >= 0.02:
            fired.append(("price 2 to 10 percent", "hold"))
    if float(fields["Quantity"]) * (limit or price) > float(client["max_order_usd"]):
        fired.append(("over client maximum", "hold"))
    if fields["Instrument"] in restricted:
        fired.append(("restricted", "reject"))
    if fields["Instrument"] not in client["allowed_instruments"].split(";"):
        fired.append(("not allowed", "hold"))
    return fired


def verdict(fired: list[tuple[str, str]]) -> str:
    found = {v for _, v in fired}
    return next((v for v in ("reject", "hold") if v in found), "release")


@pytest.mark.parametrize("name,expected", TICKETS.items())
def test_each_ticket_keeps_its_verdict_at_any_plausible_price(name, expected):
    fields = ticket(name)
    client = clients()[fields["Client ID"]]
    restricted = {r["instrument"] for r in rows("restricted.csv")}
    low, high = PLAUSIBLE[fields["Instrument"]]
    steps = 200
    for i in range(steps + 1):
        price = low * (high / low) ** (i / steps)
        fired = fired_rules(fields, client, restricted, price)
        assert verdict(fired) == expected, f"{name} at {price:.2f}: {fired}"
        assert len(fired) == (0 if expected == "release" else 1), f"{name} at {price:.2f}: {fired}"
