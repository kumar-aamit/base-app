"""`make wait`: wait for the Gitea Actions build and deploy of HEAD, then print the version and the app URL.

Without GITEA_INSTANCE_URL and GITEA_TOKEN (a laptop), it polls APP_URL/api/version for the commit instead."""
import os
import sys
import time
import urllib.error
from collections.abc import Callable, Mapping

from . import lab

FAILED = {"failure", "cancelled", "skipped"}  # success ends the wait; waiting, blocked, running, unknown keep it going


class WaitError(Exception):
    pass


class NoTasksApi(Exception):
    pass


def wait_for_commit(
    url: str,
    commit: str,
    timeout: float = 300,
    interval: float = 2,
    insecure: bool = True,
    fetch: Callable[[str], dict] | None = None,
) -> tuple[float, str]:
    """Poll url/api/version until it reports commit; returns the seconds taken and the version it reports."""
    fetch = fetch or (lambda u: lab.fetch_json(u, insecure=insecure, timeout=5))
    version_url = f"{url.rstrip('/')}/api/version"
    start = time.monotonic()
    seen = "nothing (unreachable)"
    while True:
        try:
            body = fetch(version_url)
            seen = body.get("commit") or "no commit"
        except (OSError, ValueError):
            body = {}
        elapsed = time.monotonic() - start
        if seen == commit:
            return elapsed, str(body.get("version") or "dev")
        if elapsed >= timeout:
            raise TimeoutError(f"{url} still reports {seen} after {timeout:g} s; expected {commit}")
        time.sleep(interval)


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
    **wait_kw,
) -> int:
    env = os.environ if env is None else env
    commit = commit or lab.git("rev-parse", "HEAD")
    insecure = lab.insecure(env)
    repo = lab.gitea(env, remote, fetch)
    url = lab.app_url(env, repo)
    probe = probe or (lambda u: lab.fetch_json(u, insecure=insecure, timeout=5))

    if repo is None:
        return poll_app(url, commit, 300, probe)
    print(f"waiting for Gitea Actions to build and deploy {commit[:7]} ...", flush=True)
    try:
        run, elapsed = wait_for_run(repo, commit, **wait_kw)
    except NoTasksApi:
        print("this Gitea has no Actions tasks API (HTTP 404); polling the app URL for 60 s instead")
        return poll_app(url, commit, 60, probe)
    except WaitError as exc:
        print(exc, file=sys.stderr)
        return 1

    done = f"v{run.get('run_number')} deployed in {elapsed:.0f} s"
    if not url:
        print(f"{done}. {lab.UNKNOWN_URL}")
        return 0
    try:
        seen = probe(f"{url}/api/version").get("commit")
    except (OSError, ValueError):
        print(f"{done} at {url} (this machine cannot reach the app; open it in a browser)")
        return 0
    if seen == commit:
        print(f"v{run.get('run_number')} live in {elapsed:.0f} s at {url}")
    else:
        print(f"{done} at {url}, which still serves {str(seen)[:7]}; refresh it in a minute")
    return 0


def poll_app(url: str, commit: str, timeout: float, fetch: Callable[[str], dict]) -> int:
    if not url:
        print(lab.UNKNOWN_URL, file=sys.stderr)
        return 2
    print(f"waiting for {url} to serve {commit[:7]} ...", flush=True)
    try:
        elapsed, version = wait_for_commit(url, commit, timeout=timeout, fetch=fetch)
    except TimeoutError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"v{version} live in {elapsed:.0f} s at {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
