import io
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baseapp import check, lab, restore, ship, smoke, wait
from baseapp.config import Settings
from baseapp.main import create_app
from tests.test_check_smoke import client_fetch
from tests.test_wait import GITEA, REMOTE, SHA, Clock, gitea_fetch

ROOT = Path(__file__).resolve().parent.parent
URL = "https://team-app.example"
STEP_1 = ROOT / "catalog" / "trade-ticket-check" / "checkpoints" / "step-1"
IDENTITY = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **IDENTITY}).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A team repo clone with the Trade Ticket step 1 app pushed, and the catalog checkpoints beside it."""
    for key, value in IDENTITY.items():
        monkeypatch.setenv(key, value)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "remote.git")
    git(tmp_path, "clone", "-q", "remote.git", "work")
    work = tmp_path / "work"
    shutil.copytree(STEP_1, work / "app")
    shutil.copytree(ROOT / "catalog", work / "catalog", ignore=shutil.ignore_patterns("__pycache__"))
    (work / ".gitignore").write_text("__pycache__/\n*.pyc\nlab.env\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "Trade Ticket step 1")
    git(work, "push", "-q", "origin", "HEAD:main")
    git(work, "branch", "-q", "--set-upstream-to", "origin/main")
    return work


def head(work):
    return git(work, "rev-parse", "HEAD")


def live_wait(work, version="140", **kw):
    """make wait as on a laptop: the app at URL serves HEAD, or whatever probe says."""
    probe = kw.pop("probe", lambda u: {"commit": head(work), "version": version})
    return lambda: wait.main(env={"APP_URL": URL}, remote="", cwd=str(work), probe=probe, **kw)


def mock_smoke(work, fetch=None):
    def run():
        tc = TestClient(create_app(Settings.from_env({"APP_DIR": str(work / "app"), "LLM_MOCK": "1"})))
        return smoke.main(url=URL, fetch=fetch or client_fetch(tc), env={}, app_dir=work / "app")
    return run


def run_ship(work, message="Shorter screen description", env=None, **stages):
    out = io.StringIO()
    stages.setdefault("check", lambda: check.main(app_dir=work / "app"))
    stages.setdefault("wait", live_wait(work))
    stages.setdefault("smoke", mock_smoke(work))
    code = ship.main(message, env=env or {}, cwd=str(work), out=out, **stages)
    return code, out.getvalue()


def summary(out):
    return out.split("== ship summary\n", 1)[1].strip().splitlines()


def edit_description(work):
    screen = work / "app" / "screens" / "review.yaml"
    screen.write_text(screen.read_text().replace("description: Paste a held order ticket and pick the client.",
                                                 "description: Paste a held ticket and pick the client."))


def never(stage):
    return lambda: pytest.fail(f"{stage} ran")


def test_success_commits_only_app_pushes_and_ends_with_one_summary(repo):
    edit_description(repo)
    (repo / "notes.txt").write_text("outside app/ is never committed\n")
    code, out = run_ship(repo)
    print(out)
    assert code == 0, out
    lines = summary(out)
    assert lines[0] == "check: All checks passed."
    assert lines[1] == f"commit: {head(repo)[:7]} Shorter screen description"
    assert lines[2] == f"push: pushed {head(repo)[:7]} to origin/main"
    assert lines[3] == f"v140 live in 0 s at {URL}"
    assert [line.split()[0] for line in lines[4:7]] == ["ok", "ok", "ok"] and lines[7] == "3 examples, 3 ok"
    assert lines[-1] == f"ship: v140 live at {URL}, 3 examples, 3 ok"
    assert git(repo, "log", "-1", "--format=%s", "origin/main") == "Shorter screen description"
    assert git(repo, "show", "--name-only", "--format=", "HEAD") == "app/screens/review.yaml"
    assert git(repo, "status", "--porcelain") == "?? notes.txt"


def test_the_wait_line_is_in_the_summary_exactly_as_make_wait_printed_it(repo):
    edit_description(repo)
    code, out = run_ship(repo)
    printed = [line for line in out.split("== ship summary")[0].splitlines() if line.startswith("v140")]
    assert code == 0 and printed == [f"v140 live in 0 s at {URL}"] and printed[0] in summary(out)


def test_a_failing_check_stops_before_the_commit_with_its_first_problem(repo):
    (repo / "app" / "prompts" / "review.md").unlink()
    before = head(repo)
    code, out = run_ship(repo, wait=never("wait"), smoke=never("smoke"))
    print(out)
    assert code == 1
    first = next(line for line in out.splitlines() if line.startswith("FAIL  "))
    assert summary(out)[-1] == f"ship: FAILED at check: {first[len('FAIL  '):]}"
    assert summary(out)[0].startswith("check: ") and "problem" in summary(out)[0]
    assert head(repo) == before and "== ship: commit" not in out


def test_no_changes_still_waits_and_smokes_the_pushed_head(repo):
    code, out = run_ship(repo)
    assert code == 0, out
    assert "commit: no changes in app/ to commit" in summary(out)
    assert f"push: {head(repo)[:7]} is already pushed to origin/main" in summary(out)
    assert summary(out)[-1] == f"ship: v140 live at {URL}, 3 examples, 3 ok"


def test_an_empty_message_commits_with_the_default(repo):
    edit_description(repo)
    assert run_ship(repo, message="  ")[0] == 0
    assert git(repo, "log", "-1", "--format=%s") == ship.DEFAULT_MESSAGE


def test_a_rejected_push_says_to_pull_and_never_waits(repo, tmp_path):
    git(tmp_path, "clone", "-q", "remote.git", "other")
    (tmp_path / "other" / "README.md").write_text("someone else pushed\n")
    git(tmp_path / "other", "add", "README.md")
    git(tmp_path / "other", "commit", "-q", "-m", "other")
    git(tmp_path / "other", "push", "-q")
    edit_description(repo)
    code, out = run_ship(repo, wait=never("wait"), smoke=never("smoke"))
    assert code == 1
    assert summary(out)[-1].startswith("ship: FAILED at push: ")
    assert summary(out)[-1].endswith("; run git pull --rebase, then make ship again")


def test_the_live_commit_not_being_head_fails_at_wait_with_the_make_wait_line(repo):
    edit_description(repo)
    clock = Clock()
    code, out = run_ship(repo, wait=live_wait(repo, probe=lambda u: {"commit": "b" * 40, "version": "139"},
                                              clock=clock, sleep=clock.sleep), smoke=never("smoke"))
    print(out)
    assert code == 1
    assert summary(out)[-1] == (f"ship: FAILED at wait: make wait: live commit bbbbbbb is not HEAD "
                                f"{head(repo)[:7]} after 300 s")


def test_a_config_error_fails_at_wait(repo):
    error = "app/screens/review.yaml has knowledge: knowledge/ but app/knowledge/ is missing"
    code, out = run_ship(repo, wait=live_wait(repo, probe=lambda u: {"commit": head(repo), "version": "141",
                                                                    "config_error": error}), smoke=never("smoke"))
    assert code == 1
    assert summary(out)[-1] == f"ship: FAILED at wait: make wait: v141 is live at {URL} but the app did not load: {error}"


def test_uncommitted_app_changes_are_still_refused_by_the_wait_guard(repo):
    def commit_fails_quietly():
        (repo / "app" / "data" / "late.csv").write_text("a,b\n")
        return wait.main(env={"APP_URL": URL}, remote="", cwd=str(repo), probe=never("probe"))
    code, out = run_ship(repo, wait=commit_fails_quietly, smoke=never("smoke"))
    assert code == 1 and summary(out)[-1] == ("ship: FAILED at wait: make wait: app/ has uncommitted changes; "
                                              "commit and push them first")


def test_a_failing_live_example_fails_at_smoke_with_its_line(repo):
    def fetch(method, url, body=None, timeout=None):
        if url.endswith("/api/version"):
            return 200, {"commit": head(repo), "version": "140"}
        if url.endswith("/api/screens"):
            return 200, [{"name": "review", "examples": ["Fat finger (0401)"]}]
        return 200, {"error": "the answer did not fit the screen: assessment must be text"}
    code, out = run_ship(repo, smoke=mock_smoke(repo, fetch))
    print(out)
    assert code == 1
    lines = summary(out)
    assert f"v140 live in 0 s at {URL}" in lines and "1 example, 0 ok, 1 failed" in lines
    assert lines[-1].startswith("ship: FAILED at smoke: review Fat finger (0401) the answer did not fit the screen: "
                                "assessment must be text; tell the prompt to answer in plain sentences")


def test_an_unreachable_app_is_deployed_and_smoke_is_skipped(repo):
    def unreachable(u):
        raise OSError("no route to host")
    gitea = {**GITEA, "GITEA_TOKEN": "secret-token"}
    clock = Clock()
    code, out = run_ship(repo, wait=lambda: wait.main(env=gitea, remote=REMOTE, commit=SHA,
                                                      fetch=gitea_fetch(["success"], url_var=URL), probe=unreachable,
                                                      clock=clock, sleep=clock.sleep),
                         smoke=lambda: smoke.main(url=URL, fetch=lambda *a, **k: (_ for _ in ()).throw(OSError()),
                                                  env={}))
    assert code == 0, out
    assert f"v12 deployed in 0 s at {URL} (this machine cannot reach the app; open it in a browser)" in summary(out)
    assert summary(out)[-1] == (f"ship: v12 deployed at {URL}, smoke skipped: this machine cannot reach the app; "
                                f"open it in a browser and click an example")


def test_an_unknown_url_is_never_composed_and_smoke_does_not_run(repo):
    clock = Clock()
    code, out = run_ship(repo, wait=lambda: wait.main(env=GITEA, remote=REMOTE, commit=SHA,
                                                      fetch=gitea_fetch(["success"]), clock=clock, sleep=clock.sleep),
                         smoke=never("smoke"))
    assert code == 0
    assert summary(out)[-2] == f"v12 deployed in 0 s. {lab.UNKNOWN_URL}"
    assert summary(out)[-1].startswith("ship: v12 deployed, but the app URL is unknown: ask the user for it")


def test_tokens_and_url_passwords_are_never_printed(repo):
    env = {"GITEA_TOKEN": "gta_s3cr3t_t0ken", "LLM_API_KEY": "sk-live-key"}

    def leaky():
        print("cloning https://admin:gta_s3cr3t_t0ken@gitea.example.com/admin/team-7.git with sk-live-key")
        print("and https://admin:hunter22@gitea.example.com/x.git")
        return 1
    code, out = run_ship(repo, env=env, wait=leaky, smoke=never("smoke"))
    assert code == 1
    for secret in ("gta_s3cr3t_t0ken", "sk-live-key", "hunter22"):
        assert secret not in out
    assert "https://admin:***@gitea.example.com/x.git" in out


def test_a_quiet_stage_gets_a_line_every_heartbeat_and_none_in_the_summary(repo):
    def slow():
        time.sleep(0.5)
        print(f"v140 live in 0 s at {URL}")
        return 0
    out = io.StringIO()
    code = ship.main("x", env={}, cwd=str(repo), out=out, heartbeat=0.1, check=lambda: 0, wait=slow,
                     smoke=mock_smoke(repo))
    text = out.getvalue()
    assert code == 0, text
    assert "  ship: still running wait, " in text and "let it finish" in text
    assert not any("still running" in line for line in summary(text))


def test_a_stage_that_crashes_is_a_failure_line_not_a_traceback(repo):
    def boom():
        raise RuntimeError("connection reset")
    code, out = run_ship(repo, smoke=boom)
    assert code == 1 and "Traceback" not in out
    assert summary(out)[-1] == "ship: FAILED at smoke: smoke stopped: RuntimeError: connection reset"


def test_restore_without_to_lists_the_checkpoints_and_changes_nothing(repo, capsys):
    assert restore.main("", env={}, root=repo, ship=lambda m: pytest.fail("shipped")) == 0
    out = capsys.readouterr().out
    assert "nothing was changed" in out
    for name in ("netconf-guard", "trade-ticket-1", "trade-ticket-2", "trade-ticket-3a"):
        assert f"make restore TO={name}" in out
    assert git(repo, "status", "--porcelain") == ""


def test_restore_of_an_unknown_checkpoint_fails_and_lists_them(repo, capsys):
    assert restore.main("trade-ticket-9", env={}, root=repo, ship=lambda m: pytest.fail("shipped")) == 1
    out = capsys.readouterr().out
    assert "there is no checkpoint trade-ticket-9" in out and "make restore TO=trade-ticket-2" in out


def test_restore_replaces_app_and_ships_it_with_the_restore_message(repo, capsys):
    (repo / "app" / "knowledge").mkdir()
    (repo / "app" / "knowledge" / "half-done.md").write_text("# Half done\n")
    out = io.StringIO()

    def ship_it(message):
        return ship.main(message, env={}, cwd=str(repo), out=out, check=lambda: check.main(app_dir=repo / "app"),
                         wait=live_wait(repo, "141"), smoke=mock_smoke(repo))
    assert restore.main("trade-ticket-2", env={}, root=repo, ship=ship_it) == 0
    assert "restore: app/ is now trade-ticket-2" in capsys.readouterr().out
    source = repo / "catalog" / "trade-ticket-check" / "checkpoints" / "step-2"
    assert sorted(git(repo, "ls-files", "app").splitlines()) == sorted(
        f"app/{p.relative_to(source).as_posix()}" for p in source.rglob("*") if p.is_file())
    assert git(repo, "log", "-1", "--format=%s", "origin/main") == "Restore checkpoint trade-ticket-2"
    assert summary(out.getvalue())[-1] == f"ship: v141 live at {URL}, 3 examples, 3 ok"


def fake_python(tmp_path):
    """A stand-in for .venv/bin/python that records its arguments, MSG and TO instead of running."""
    record = tmp_path / "ran"
    py = tmp_path / "python"
    py.write_text(f'#!/bin/sh\necho "$@|$MSG|$TO|$APP_DIR" > {record}\n')
    py.chmod(0o755)
    return py, record


@pytest.mark.parametrize("target,arg,module", [("ship", 'MSG=Add the "risk" score', "ship"),
                                               ("restore", "TO=trade-ticket-2", "restore")])
def test_make_targets_run_unbuffered_without_a_terminal_and_pass_msg_and_to(tmp_path, target, arg, module):
    py, record = fake_python(tmp_path)
    r = subprocess.run(["make", "-s", target, f"PY={py}", arg], cwd=ROOT, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=10, env={**os.environ, "MSG": "", "TO": ""})
    assert r.returncode == 0, r.stderr
    args, msg, to, app_dir = record.read_text().strip().split("|")
    assert args == f"-u -m baseapp.{module}" and app_dir == "app"
    assert (msg, to) == (('Add the "risk" score', "") if target == "ship" else ("", "trade-ticket-2"))
