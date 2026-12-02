import re
from pathlib import Path

import pytest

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


def test_netconf_brief_has_three_prompts():
    assert len(prompts("catalog/netconf-guard.md")) == 3


def test_trade_ticket_build_prompts_each_name_an_existing_step_file():
    brief = prompts("catalog/trade-ticket-check.md")
    named = [re.findall(r"catalog/trade-ticket-check/[\w-]+\.md", p) for p in brief[1:5]]
    assert [len(n) for n in named] == [1, 1, 1, 1]
    assert all((ROOT / n[0]).is_file() for n in named)


def test_guide_sends_the_briefs_three_prompts_word_for_word():
    brief = prompts("catalog/it-alert-triage.md")
    assert len(brief) == 3 and prompts("GUIDE.md") == brief
