import subprocess
import urllib.error

import pytest

from baseapp import lab, wait
from baseapp.wait import WaitError, wait_for_commit, wait_for_run

GITEA = {"GITEA_INSTANCE_URL": "https://gitea.example.com/", "GITEA_TOKEN": "secret-token"}
REMOTE = "https://gitea.example.com/admin/team-7.git"
API = "https://gitea.example.com/api/v1/repos/admin/team-7"
SHA = "a" * 40


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.now += s


def run(status, sha=SHA, n=12):
    return {"id": n, "run_number": n, "head_sha": sha, "status": status,
            "url": f"https://gitea.example.com/admin/team-7/actions/runs/{n}"}


def gitea_fetch(statuses, url_var=None):
    """Answers the tasks endpoint with the next status (None: no run yet) and the APP_URL variable."""
    seen = iter(statuses)

    def fetch(url):
        if url.endswith("/actions/variables/APP_URL"):
            if url_var is None:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return {"name": "APP_URL", "data": url_var}
        assert url.startswith(f"{API}/actions/tasks")
        status = next(seen)
        return {"workflow_runs": ([run(status)] if status else []) + [run("success", sha="b" * 40, n=11)],
                "total_count": 2}
    return fetch


def main(capsys, statuses, env=None, url_var=None, probe=None, **kw):
    clock = Clock()
    code = wait.main(env={**GITEA, **(env or {})}, remote=REMOTE, commit=SHA, fetch=gitea_fetch(statuses, url_var),
                     probe=probe or (lambda u: {"commit": SHA}), clock=clock, sleep=clock.sleep, **kw)
    out = capsys.readouterr()
    assert "secret-token" not in out.out + out.err
    return code, out.out + out.err


def test_repo_path_from_the_clone_url():
    assert lab.repo_path(REMOTE) == "admin/team-7"
    assert lab.repo_path("git@gitea.example.com:admin/team-7.git") == "admin/team-7"
    assert lab.repo_path("") == ""


def test_success_reports_the_run_number_and_the_url_from_the_repo_variable(capsys):
    code, out = main(capsys, [None, "waiting", "running", "success"], url_var="https://team-7.apps.example.com/")
    assert code == 0, out
    assert "v12 live in 15 s at https://team-7.apps.example.com" in out


def test_repo_variable_wins_over_app_url_in_lab_env(capsys):
    code, out = main(capsys, ["success"], env={"APP_URL": "https://guessed.example.com"}, url_var="https://real.example.com")
    assert code == 0 and "at https://real.example.com" in out and "guessed" not in out


def test_app_url_in_lab_env_is_used_when_the_repo_has_no_variable(capsys):
    code, out = main(capsys, ["success"], env={"APP_URL": "https://mine.example.com"}, url_var=None)
    assert code == 0 and "at https://mine.example.com" in out


def test_unreachable_app_still_counts_as_deployed(capsys):
    def probe(u):
        raise OSError("no route to host")
    code, out = main(capsys, ["running", "success"], url_var="https://team-7.apps.example.com", probe=probe)
    assert code == 0
    assert "v12 deployed in 5 s at https://team-7.apps.example.com (this machine cannot reach the app" in out


def test_failed_run_names_its_status_and_url(capsys):
    code, out = main(capsys, ["running", "failure"], url_var="https://team-7.apps.example.com")
    assert code == 1
    assert "run #12 for aaaaaaa ended failure: https://gitea.example.com/admin/team-7/actions/runs/12" in out


def test_no_run_gives_up_after_the_start_timeout(capsys):
    code, out = main(capsys, [None] * 100, url_var="https://x.example.com", start_timeout=20)
    assert code == 1 and "Gitea Actions did not start a run for aaaaaaa within 20 s" in out


def test_long_run_gives_up_and_reports_progress(capsys):
    code, out = main(capsys, ["running"] * 100, url_var="https://x.example.com", timeout=60, report_every=30)
    assert code == 1 and "  running, 30 s" in out and "is still running after 60 s" in out


def test_unknown_url_is_never_composed(capsys):
    code, out = main(capsys, ["success"])
    assert code == 0 and "v12 deployed in 0 s." in out and "Ask the user" in out and "apps." not in out


def test_old_gitea_without_tasks_api_falls_back_to_polling_the_app(capsys):
    def fetch(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    code = wait.main(env={**GITEA, "APP_URL": "https://x.example.com"}, remote=REMOTE, commit=SHA, fetch=fetch,
                     probe=lambda u: {"commit": SHA, "version": "4"})
    out = capsys.readouterr().out
    assert code == 0 and "no Actions tasks API" in out and "v4 live in 0 s at https://x.example.com" in out


def test_without_gitea_it_polls_app_url_and_reports_its_version(capsys):
    code = wait.main(env={"APP_URL": "https://x.example.com"}, remote="", commit=SHA,
                     probe=lambda u: {"commit": SHA, "version": "9"})
    assert code == 0 and "v9 live in 0 s at https://x.example.com" in capsys.readouterr().out


def test_without_gitea_or_app_url_it_asks_for_the_url(capsys):
    assert wait.main(env={}, remote="", commit=SHA) == 2
    assert "Ask the user" in capsys.readouterr().err


def test_wait_for_run_picks_the_newest_run_for_the_commit():
    repo = lab.Gitea(API, lambda u: {"workflow_runs": [run("failure", n=3), run("success", n=4)]})
    assert wait_for_run(repo, SHA)[0]["run_number"] == 4


def test_returns_when_commit_matches():
    seen = iter([{"commit": "old"}, {"commit": "new", "version": "5"}])
    elapsed, version, config_error = wait_for_commit("http://a", "new", interval=0, fetch=lambda u: next(seen))
    assert elapsed >= 0 and version == "5" and config_error == ""


def test_tolerates_unreachable_while_rolling_out():
    calls = iter([OSError("refused"), {"commit": "new"}])

    def fetch(u):
        r = next(calls)
        if isinstance(r, Exception):
            raise r
        return r
    wait_for_commit("http://a", "new", interval=0, fetch=fetch)


def test_times_out_with_what_it_saw():
    with pytest.raises(TimeoutError, match=r"^make wait: live commit bbbbbbb is not HEAD aaaaaaa after 0 s$"):
        wait_for_commit("http://a", SHA, timeout=0.01, interval=0, fetch=lambda u: {"commit": "b" * 40})


def test_short_commit_from_the_app_counts_as_head():
    assert wait_for_commit("http://a", SHA, interval=0, fetch=lambda u: {"commit": SHA[:7], "version": "3"})[1] == "3"
    with pytest.raises(TimeoutError):
        wait_for_commit("http://a", SHA, timeout=0, interval=0, fetch=lambda u: {"commit": "aaa"})


def test_run_success_with_the_old_commit_still_live_fails(capsys):
    code, out = main(capsys, [None, "waiting", "running", "success"], url_var="https://x.example.com",
                     probe=lambda u: {"commit": "b" * 40, "version": "11"})
    assert code == 1, out
    assert "make wait: live commit bbbbbbb is not HEAD aaaaaaa after 75 s" in out
    assert "live in" not in out and "v11" not in out


def test_run_success_waits_for_the_new_commit_to_go_live(capsys):
    seen = iter([{"commit": "b" * 40}, {"commit": "b" * 40}, {"commit": SHA}])
    code, out = main(capsys, [None, "waiting", "running", "success"], url_var="https://x.example.com",
                     probe=lambda u: next(seen))
    assert code == 0, out
    assert "v12 live in 17 s at https://x.example.com" in out


KNOWLEDGE_MISSING = ("app/screens/review.yaml has knowledge: knowledge/ but app/knowledge/ is missing: create "
                     "app/knowledge/ with at least one .md document, or remove the knowledge line")


def test_live_commit_whose_app_did_not_load_fails_with_its_config_error(capsys):
    code, out = main(capsys, ["running", "success"], url_var="https://x.example.com",
                     probe=lambda u: {"commit": SHA, "version": "12", "config_error": KNOWLEDGE_MISSING})
    assert code == 1, out
    assert out.splitlines()[-1] == f"make wait: v12 is live at https://x.example.com but the app did not load: " \
                                   f"{KNOWLEDGE_MISSING}"
    assert "live in" not in out


def test_live_commit_with_a_null_config_error_keeps_the_usual_line(capsys):
    code, out = main(capsys, ["success"], url_var="https://x.example.com",
                     probe=lambda u: {"commit": SHA, "config_error": None})
    assert code == 0 and out.splitlines()[-1] == "v12 live in 0 s at https://x.example.com"


def test_without_gitea_a_config_error_fails_and_its_problems_share_one_line(capsys):
    error = f"{KNOWLEDGE_MISSING}\napp/prompts/review.md is missing"
    code = wait.main(env={"APP_URL": "https://x.example.com"}, remote="", commit=SHA,
                     probe=lambda u: {"commit": SHA, "version": "9", "config_error": error})
    out = capsys.readouterr()
    assert code == 1 and "live in" not in out.out
    assert out.err.strip() == (f"make wait: v9 is live at https://x.example.com but the app did not load: "
                               f"{KNOWLEDGE_MISSING}; app/prompts/review.md is missing")


def test_without_gitea_the_old_commit_times_out(capsys):
    clock = Clock()
    code = wait.main(env={"APP_URL": "https://x.example.com"}, remote="", commit=SHA,
                     probe=lambda u: {"commit": "b" * 40, "version": "8"}, clock=clock, sleep=clock.sleep)
    out = capsys.readouterr()
    assert code == 1 and "make wait: live commit bbbbbbb is not HEAD aaaaaaa after 300 s" in out.err
    assert "live in" not in out.out


def test_without_gitea_an_unreachable_app_is_not_live(capsys):
    def probe(u):
        raise OSError("no route to host")
    clock = Clock()
    code = wait.main(env={"APP_URL": "https://x.example.com"}, remote="", commit=SHA, probe=probe,
                     clock=clock, sleep=clock.sleep)
    assert code == 1
    assert "did not answer for 300 s, so HEAD aaaaaaa is not confirmed live" in capsys.readouterr().err


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def clone(tmp_path):
    """A clone of a bare repo with one pushed commit that has app/app.yaml."""
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "remote.git")
    git(tmp_path, "clone", "-q", "remote.git", "work")
    work = tmp_path / "work"
    (work / "app").mkdir()
    (work / "app" / "app.yaml").write_text("name: Demo\n")
    git(work, "add", "app")
    git(work, "commit", "-q", "-m", "first")
    git(work, "push", "-q", "origin", "HEAD:main")
    git(work, "branch", "-q", "--set-upstream-to", "origin/main")
    return work


def laptop_main(work, probe):
    return wait.main(env={"APP_URL": "https://x.example.com"}, remote="", cwd=str(work), probe=probe)


def test_dirty_app_fails_before_waiting(clone, capsys):
    (clone / "app" / "app.yaml").write_text("name: Changed\n")
    assert laptop_main(clone, probe=lambda u: pytest.fail("polled the app")) == 1
    assert capsys.readouterr().err.strip() == "make wait: app/ has uncommitted changes; commit and push them first"


def test_untracked_file_in_app_fails_before_waiting(clone, capsys):
    (clone / "app" / "hooks.py").write_text("")
    assert laptop_main(clone, probe=lambda u: pytest.fail("polled the app")) == 1
    assert "app/ has uncommitted changes" in capsys.readouterr().err


def test_unpushed_head_fails_before_waiting(clone, capsys):
    (clone / "app" / "app.yaml").write_text("name: Changed\n")
    git(clone, "commit", "-q", "-am", "second")
    short = git(clone, "rev-parse", "--short=7", "HEAD")
    assert laptop_main(clone, probe=lambda u: pytest.fail("polled the app")) == 1
    assert capsys.readouterr().err.strip() == f"make wait: HEAD {short} is not pushed; run git push first"


def test_branch_without_upstream_that_is_not_on_the_remote_fails(clone, capsys):
    git(clone, "checkout", "-q", "-b", "local-only")
    git(clone, "commit", "-q", "--allow-empty", "-m", "local")
    assert laptop_main(clone, probe=lambda u: pytest.fail("polled the app")) == 1
    assert "is not pushed; run git push first" in capsys.readouterr().err


def test_outside_a_git_repo_it_says_so(tmp_path, capsys):
    assert laptop_main(tmp_path, probe=lambda u: pytest.fail("polled the app")) == 1
    assert capsys.readouterr().err.startswith("make wait: cannot read HEAD: ")


def test_pushed_head_that_is_live_succeeds_with_the_usual_line(clone, capsys):
    head = git(clone, "rev-parse", "HEAD")
    (clone / "notes.txt").write_text("outside app/ does not block the wait\n")
    assert laptop_main(clone, probe=lambda u: {"commit": head, "version": "9"}) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "v9 live in 0 s at https://x.example.com"


def test_wait_error_is_raised_for_a_refused_token():
    def fetch(u):
        raise urllib.error.HTTPError(u, 401, "Unauthorized", {}, None)
    with pytest.raises(WaitError, match="HTTP 401"):
        wait_for_run(lab.Gitea(API, fetch), SHA)
