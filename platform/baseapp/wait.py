"""`make wait`: wait for the Gitea Actions build and deploy of HEAD, then print the version and the app URL.

It first refuses to wait when app/ has uncommitted changes or HEAD is not pushed, and it reports `live` only when
the app's /api/version serves HEAD with no config_error. Without GITEA_INSTANCE_URL and GITEA_TOKEN (a laptop), it polls
APP_URL/api/version for the commit instead."""
import os
import subprocess
import sys
import time
import urllib.error
from collections.abc import Callable, Mapping

from . import lab

FAILED = {"failure", "cancelled", "skipped"}  # success ends the wait; waiting, blocked, running, unknown keep it going
LIVE_TIMEOUT = 60  # after the run succeeds, how long the app may keep serving the previous commit


class WaitError(Exception):
    pass


class NoTasksApi(Exception):
    pass


class Unreachable(TimeoutError):
    pass


def _git(cwd: str | None, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise WaitError(f"make wait: cannot run git ({exc})") from None


def _why(result: subprocess.CompletedProcess) -> str:
    return (result.stderr.strip().splitlines() or [f"exit code {result.returncode}"])[-1]


def pushed_head(cwd: str | None = None) -> str:
    """HEAD's full sha, if app/ has no uncommitted changes and HEAD is on the remote; else raises WaitError."""
    head = _git(cwd, "rev-parse", "HEAD")
    if head.returncode:
        raise WaitError(f"make wait: cannot read HEAD: {_why(head)}")
    commit = head.stdout.strip()
    status = _git(cwd, "status", "--porcelain", "--", "app")
    if status.returncode:
        raise WaitError(f"make wait: git status failed: {_why(status)}")
    if status.stdout.strip():
        raise WaitError("make wait: app/ has uncommitted changes; commit and push them first")
    ahead = _git(cwd, "rev-list", "--count", "@{u}..HEAD")
    if ahead.returncode == 0:
        pushed = ahead.stdout.strip() == "0"
    else:  # no upstream: pushed if any remote-tracking branch has HEAD
        remote = _git(cwd, "branch", "-r", "--contains", "HEAD")
        if remote.returncode:
            raise WaitError(f"make wait: cannot tell whether HEAD {commit[:7]} is pushed: {_why(remote)}")
        pushed = bool(remote.stdout.strip())
    if not pushed:
        raise WaitError(f"make wait: HEAD {commit[:7]} is not pushed; run git push first")
    return commit


def is_commit(seen: str, commit: str) -> bool:
    """The app serves commit: the same sha, or a prefix of it at least 7 characters long."""
    return seen == commit or (len(seen) >= 7 and commit.startswith(seen))


def wait_for_commit(
    url: str,
    commit: str,
    timeout: float = 300,
    interval: float = 2,
    insecure: bool = True,
    fetch: Callable[[str], dict] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    start: float | None = None,
) -> tuple[float, str, str]:
    """Poll url/api/version until it reports commit; returns the seconds since start, the version it reports and
    its config_error on one line ("" when the app loaded)."""
    fetch = fetch or (lambda u: lab.fetch_json(u, insecure=insecure, timeout=5))
    version_url = f"{url.rstrip('/')}/api/version"
    start = clock() if start is None else start
    seen = ""
    while True:
        try:
            body = fetch(version_url)
            seen = str(body.get("commit") or "none")
        except (OSError, ValueError):
            body = {}
        elapsed = clock() - start
        if is_commit(seen, commit):
            return elapsed, str(body.get("version") or "dev"), lab.config_error(body)
        if elapsed >= timeout:
            if not seen:
                raise Unreachable(f"make wait: {url} did not answer for {elapsed:.0f} s, "
                                  f"so HEAD {commit[:7]} is not confirmed live")
            raise TimeoutError(f"make wait: live commit {seen[:7]} is not HEAD {commit[:7]} after {elapsed:.0f} s")
        sleep(interval)


def find_run(tasks: dict, commit: str) -> dict | None:
    runs = [r for r in tasks.get("workflow_runs") or [] if r.get("head_sha") == commit]
    return max(runs, key=lambda r: (r.get("run_number") or 0, r.get("id") or 0), default=None)


def wait_for_run(
    repo: lab.Gitea,
    commit: str,
    start_timeout: float = 90,
    timeout: float = 600,
    interval: float = 5,
    report_every: float = 30,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict, float]:
    """Poll the repo's Actions tasks until the run for commit succeeds; returns the run and the seconds taken."""
    start = last_report = clock()
    run, status = None, "not started"
    while True:
        try:
            run = find_run(repo.fetch(f"{repo.api}/actions/tasks?limit=20"), commit) or run
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NoTasksApi() from None
            if exc.code in (401, 403):
                raise WaitError(f"Gitea refused GITEA_TOKEN for the Actions API (HTTP {exc.code})") from None
        except (OSError, ValueError):
            pass
        elapsed = clock() - start
        if run:
            status = run.get("status") or "unknown"
            if status == "success":
                return run, elapsed
            if status in FAILED:
                raise WaitError(f"run #{run.get('run_number')} for {commit[:7]} ended {status}: {run.get('url', '')}")
        elif elapsed >= min(start_timeout, timeout):
            raise WaitError(f"Gitea Actions did not start a run for {commit[:7]} within {start_timeout:g} s")
        if elapsed >= timeout:
            raise WaitError(f"run #{run.get('run_number')} for {commit[:7]} is still {status} after {timeout:g} s: "
                            f"{run.get('url', '')}")
        if clock() - last_report >= report_every:
            print(f"  {status}, {elapsed:.0f} s", flush=True)
            last_report = clock()
        sleep(interval)


def main(
    env: Mapping[str, str] | None = None,
    remote: str | None = None,
    commit: str | None = None,
    fetch: Callable[[str], dict] | None = None,
    probe: Callable[[str], dict] | None = None,
    cwd: str | None = None,
    live_timeout: float = LIVE_TIMEOUT,
    **wait_kw,
) -> int:
    """commit defaults to HEAD after checking that app/ is committed and HEAD is pushed."""
    env = os.environ if env is None else env
    if commit is None:
        try:
            commit = pushed_head(cwd)
        except WaitError as exc:
            print(exc, file=sys.stderr)
            return 1
    insecure = lab.insecure(env)
    repo = lab.gitea(env, remote, fetch)
    url = lab.app_url(env, repo)
    probe = probe or (lambda u: lab.fetch_json(u, insecure=insecure, timeout=5))
    clock, sleep = wait_kw.get("clock", time.monotonic), wait_kw.get("sleep", time.sleep)

    if repo is None:
        return poll_app(url, commit, 300, probe, clock, sleep)
    print(f"waiting for Gitea Actions to build and deploy {commit[:7]} ...", flush=True)
    try:
        run, elapsed = wait_for_run(repo, commit, **wait_kw)
    except NoTasksApi:
        print("this Gitea has no Actions tasks API (HTTP 404); polling the app URL for 60 s instead")
        return poll_app(url, commit, 60, probe, clock, sleep)
    except WaitError as exc:
        print(exc, file=sys.stderr)
        return 1

    done = f"v{run.get('run_number')} deployed in {elapsed:.0f} s"
    if not url:
        print(f"{done}. {lab.UNKNOWN_URL}")
        return 0
    try:
        probe(f"{url}/api/version")
    except (OSError, ValueError):
        print(f"{done} at {url} (this machine cannot reach the app; open it in a browser)")
        return 0
    try:
        elapsed, _, config_error = wait_for_commit(url, commit, timeout=elapsed + live_timeout, fetch=probe,
                                                   clock=clock, sleep=sleep, start=clock() - elapsed)
    except TimeoutError as exc:
        print(exc, file=sys.stderr)
        return 1
    return live(str(run.get("run_number")), elapsed, url, config_error)


def live(version: str, elapsed: float, url: str, config_error: str) -> int:
    if config_error:
        print(f"make wait: v{version} is live at {url} but the app did not load: {config_error}", file=sys.stderr)
        return 1
    print(f"v{version} live in {elapsed:.0f} s at {url}")
    return 0


def poll_app(
    url: str,
    commit: str,
    timeout: float,
    fetch: Callable[[str], dict],
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    if not url:
        print(lab.UNKNOWN_URL, file=sys.stderr)
        return 2
    print(f"waiting for {url} to serve {commit[:7]} ...", flush=True)
    try:
        elapsed, version, config_error = wait_for_commit(url, commit, timeout=timeout, fetch=fetch, clock=clock,
                                                         sleep=sleep)
    except TimeoutError as exc:
        print(exc, file=sys.stderr)
        return 1
    return live(version, elapsed, url, config_error)


if __name__ == "__main__":
    sys.exit(main())
