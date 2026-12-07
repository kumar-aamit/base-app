import re
from pathlib import Path

import pytest
import yaml

from baseapp import check

ROOT = Path(__file__).resolve().parent.parent
APPS = [
    "app",
    "docs/walkthrough/alert-triage/step-1-build/app",
    "docs/walkthrough/alert-triage/step-2-ground/app",
    "examples/alert-triage/app",
    "examples/netconf-guard/app",
] + sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs" / "gallery").glob("*/app"))


@pytest.mark.parametrize("app", APPS)
def test_every_walkthrough_step_passes_make_check(app, capsys):
    code = check.main(app_dir=ROOT / app)
    assert code == 0, capsys.readouterr().out


def prompts(path: str) -> list[str]:
    return re.findall(r"```text\n(.*?)```", (ROOT / path).read_text(), re.S)


def sample_labels(app: str) -> list[str]:
    screen = yaml.safe_load((ROOT / app / "screens" / "review.yaml").read_text())
    return [e["label"] for e in screen["examples"]]


def test_netconf_prompts_each_add_one_finished_sample_the_starter_lacks():
    starter, finished = sample_labels("app"), sample_labels("examples/netconf-guard/app")
    assert starter == ["Lab switch, basic config"] and set(starter) < set(finished)
    added = [label for label in finished if label not in starter]
    brief = prompts("catalog/netconf-guard.md")
    assert [[label for label in added if label in p] for p in brief[1:4]] == [[a] for a in added]


def test_trade_ticket_build_prompts_each_name_an_existing_step_file():
    brief = prompts("catalog/trade-ticket-check.md")
    named = [re.findall(r"catalog/trade-ticket-check/[\w-]+\.md", p) for p in brief[1:5]]
    assert [n[0].rsplit("/", 1)[1] for n in named] == [
        "step-1-build.md", "step-2-prices.md", "step-3a-policies.md", "step-3b-checks.md"]
    assert all(len(n) == 1 and (ROOT / n[0]).is_file() for n in named)
    on_disk = sorted(p.name for p in (ROOT / "catalog" / "trade-ticket-check").glob("*.md"))
    assert on_disk == sorted(n[0].rsplit("/", 1)[1] for n in named)
    assert all(len(p.split()) <= 45 for p in brief[1:5])


def test_guide_sends_the_briefs_prompts_word_for_word():
    alert = prompts("catalog/it-alert-triage.md")
    trade = prompts("catalog/trade-ticket-check.md")[1:5]
    assert len(alert) == 3 and prompts("GUIDE.md") == alert + trade
