import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BRIEFS = ROOT / "catalog" / "trade-ticket-check"
STEPS = ["step-1-build.md", "step-2-prices.md", "step-3a-policies.md", "step-3b-checks.md"]
MAX_LINES = 30
DEEPWIKI_QUESTION = (
    '"In plain words and with no code: before an order is sent, what limits does CCXT describe for a '
    "market (amount min/max, price min/max, cost or notional min, precision), where do they come from, "
    'and what should a trading desk check against them?"')


def flat(name: str) -> str:
    return " ".join((BRIEFS / name).read_text(encoding="utf-8").split())


def test_the_step_files_are_exactly_the_four_briefs():
    assert sorted(p.name for p in BRIEFS.glob("*.md")) == sorted(STEPS)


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
    assert "as `make wait` printed them" in text
    assert "the mocks cannot fix it" in text
    assert "Never report success while a check fails." in text


@pytest.mark.parametrize("name", STEPS)
def test_no_brief_mentions_what_the_redesign_dropped(name):
    text = flat(name)
    for gone in ("instruments.csv", "get_instrument", "step-2b", "check_rows", "step_lines",
                 "ticket_checks", "python3 -c"):
        assert gone not in text, f"{name} still mentions {gone}"


def test_step_1_tickets_carry_synthetic_pii_that_the_answer_never_repeats():
    text = flat("step-1-build.md")
    assert "never repeats the date of birth, national ID or IBAN" in text
    assert "`512-48-7392`" in text and "`DE25 6835 2481 0731 9462 05`" in text
    assert "no free-text note" in text and "Call no MCP server" in text


def test_step_2_fetches_prices_through_cryptocom_and_the_app_stays_offline():
    text = flat("step-2-prices.md")
    assert "`get_ticker` on the mcporter server `cryptocom`" in text
    assert "sending only the instrument name, never a ticket or client detail" in text
    assert "stop and tell the user" in text and "make them up" in text
    assert "The app itself makes no network calls." in text
    assert "`hooks.py`" in text and "not in the model" in text


def test_step_3a_asks_deepwiki_once_and_falls_back_when_blocked():
    text = flat("step-3a-policies.md")
    assert "`ask_wiki_question` once on the mcporter server `deepwiki`" in text
    assert "`ccxt/ccxt`" in text and DEEPWIKI_QUESTION in text
    assert "Never retry or reword it." in text
    assert "`Source: CCXT documentation via DeepWiki`" in text
    assert "blocked by AI Defense" in text and "`Source: desk brief`" in text
    assert "SMOKE_ALL=1 make smoke" in text


def test_step_3b_asks_for_action_steps_only_for_rules_that_fired():
    text = flat("step-3b-checks.md")
    assert "one step for each desk rule that fired" in text
    assert "never a data line" in text and "does not restate the risk value" in text
    assert "`[n]`" in text and "SMOKE_ALL=1 make smoke" in text


def test_catalog_brief_names_only_the_existing_step_files():
    text = (ROOT / "catalog" / "trade-ticket-check.md").read_text(encoding="utf-8")
    named = set(re.findall(r"step-[\w-]+\.md", text))
    assert named == set(STEPS)
    assert "2b" not in text
