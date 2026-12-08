"""`make ship MSG="what changed"`: make check, commit app/, git push, make wait and make smoke in one run, then one summary.

It stops at the first stage that fails and exits 1. It needs no terminal, prints a line at least every 30 s while a
stage runs, keeps every make wait guard (uncommitted app/, unpushed HEAD, an old live commit, config_error) and
never prints a token: GITEA_TOKEN, LLM_API_KEY and passwords in URLs are masked."""
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from . import lab

HEARTBEAT = 30.0
GIT_TIMEOUT = 120
DEFAULT_MESSAGE = "Update app"
STILL = "  ship: still running "
LIVE = re.compile(r"^v(\S+) live in \d+ s at (\S+)$")
DEPLOYED = re.compile(r"^v(\S+) deployed in \d+ s at (\S+) \(this machine cannot reach the app")
UNKNOWN = re.compile(r"^v(\S+) deployed in \d+ s\. ")
SMOKE_TOTAL = re.compile(r"^\d+ examples?, \d+ ok")
URL_PASSWORD = re.compile(r"(://[^/\s:@]+):[^/\s@]+@")


def redactor(env: Mapping[str, str]) -> Callable[[str], str]:
    secrets = sorted({env.get(k, "").strip() for k in ("GITEA_TOKEN", "LLM_API_KEY")} - {""}, key=len, reverse=True)

    def redact(text: str) -> str:
        for secret in secrets:
            text = text.replace(secret, "***")
        return URL_PASSWORD.sub(r"\1:***@", text)
    return redact


class Tee:
    """Writes through to out with secrets masked, keeps the lines of the current stage and the time of the last write."""

    def __init__(self, out, redact: Callable[[str], str], clock: Callable[[], float] = time.monotonic):
        self.out, self.redact, self.clock = out, redact, clock
        self.lock = threading.Lock()
        self.lines: list[str] = []
        self.partial = ""
        self.last = clock()

    def write(self, text: str) -> int:
        with self.lock:
            text = self.redact(text)
            self.out.write(text)
            self.out.flush()
            self.last = self.clock()
            *done, self.partial = (self.partial + text).split("\n")
            self.lines += [line for line in done if not line.startswith(STILL)]
        return len(text)

    def flush(self):
        self.out.flush()

    def take(self) -> list[str]:
        with self.lock:
            lines = self.lines + ([self.partial] if self.partial.strip() else [])
            self.lines, self.partial = [], ""
        return [line.rstrip() for line in lines if line.strip()]


class Heartbeat:
    """Prints a line when a stage has printed nothing for `every` seconds, so no one waits on silence."""

    def __init__(self, tee: Tee, every: float = HEARTBEAT):
        self.tee, self.every = tee, every
        self.stage, self.started = "", 0.0
        self.stop = threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while not self.stop.wait(min(1.0, self.every)):
            if self.stage and self.tee.clock() - self.tee.last >= self.every:
                waited = self.tee.clock() - self.started
                self.tee.write(f"{STILL}{self.stage}, {waited:.0f} s; let it finish\n")


def git(cwd: str | None, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=GIT_TIMEOUT,
                              stdin=subprocess.DEVNULL, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, "", f"git {args[0]} did not finish within {GIT_TIMEOUT} s")
    except OSError as exc:
        return subprocess.CompletedProcess(args, 1, "", f"cannot run git ({exc})")


def why(result: subprocess.CompletedProcess) -> str:
    lines = [line.strip() for line in (result.stderr + "\n" + result.stdout).splitlines() if line.strip()]
    error = next((line for line in lines if line.startswith(("error:", "fatal:", "!"))), None)
    return error or (lines[-1] if lines else f"exit code {result.returncode}")


def commit_app(cwd: str | None, message: str) -> tuple[bool, str]:
    """Commits only app/; (ok, the line to print)."""
    status = git(cwd, "status", "--porcelain", "--", "app")
    if status.returncode:
        return False, why(status)
    if not status.stdout.strip():
        return True, "commit: no changes in app/ to commit"
    for args in (("add", "-A", "--", "app"), ("commit", "-q", "-m", message, "--", "app")):
        result = git(cwd, *args)
        if result.returncode:
            return False, why(result)
    return True, f"commit: {git(cwd, 'rev-parse', '--short=7', 'HEAD').stdout.strip()} {message}"


def push(cwd: str | None) -> tuple[bool, str]:
    head = git(cwd, "rev-parse", "--short=7", "HEAD").stdout.strip()
    upstream = git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if upstream.returncode == 0:
        if git(cwd, "rev-list", "--count", "@{u}..HEAD").stdout.strip() == "0":
            return True, f"push: {head} is already pushed to {upstream.stdout.strip()}"
        result = git(cwd, "push", "-q")
    else:
        result = git(cwd, "push", "-q", "-u", "origin", "HEAD")
    if result.returncode:
        line = why(result)
        if "rejected" in line or "fetch first" in result.stderr:
            line += "; run git pull --rebase, then make ship again"
        return False, line
    where = git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").stdout.strip() or "origin"
    return True, f"push: pushed {head} to {where}"


def first_fail(lines: list[str]) -> str:
    """The first FAIL line without its prefix, else the last line."""
    for line in lines:
        if line.startswith("FAIL"):
            return " ".join(line[4:].split())
    return lines[-1] if lines else "it printed nothing"


def main(message: str | None = None, env: Mapping[str, str] | None = None, cwd: str | None = None,
         check: Callable[[], int] | None = None, wait: Callable[[], int] | None = None,
         smoke: Callable[[], int] | None = None, out=None, heartbeat: float = HEARTBEAT) -> int:
    env = os.environ if env is None else env
    message = " ".join((message if message is not None else env.get("MSG", "")).split()) or DEFAULT_MESSAGE
    app_dir = Path(cwd) / "app" if cwd else Path(env.get("APP_DIR") or "app")
    if check is None:
        from . import check as check_module
        check = lambda: check_module.main(app_dir=app_dir)  # noqa: E731
    if wait is None:
        from . import wait as wait_module
        wait = lambda: wait_module.main(env=env, cwd=cwd)  # noqa: E731
    if smoke is None:
        from . import smoke as smoke_module
        smoke = lambda: smoke_module.main(env=env, app_dir=app_dir)  # noqa: E731

    tee = Tee(out or sys.stdout, redactor(env))
    beat = Heartbeat(tee, heartbeat)
    summary: list[str] = []

    def say(line: str = ""):
        tee.write(line + "\n")
        tee.take()

    def stage(name: str, run: Callable[[], int]) -> tuple[int, list[str]]:
        say(f"== ship: {name}")
        beat.stage, beat.started = name, tee.clock()
        try:
            with redirect_stdout(tee), redirect_stderr(tee):
                code = run()
        except Exception as exc:  # a crash in a stage is reported like a failure, never as a traceback
            tee.write(f"{name} stopped: {type(exc).__name__}: {exc}\n")
            code = 1
        finally:
            beat.stage = ""
        return code, tee.take()

    def end(code: int, last: str) -> int:
        beat.stop.set()
        say()
        say("== ship summary")
        for line in summary + [last]:
            say(line)
        return code

    def failed(name: str, line: str) -> int:
        return end(1, f"ship: FAILED at {name}: {line}")

    code, lines = stage("check", check)
    summary.append(f"check: {lines[-1] if lines else f'exit code {code}'}")
    if code:
        return failed("check", first_fail(lines))

    for name, run in (("commit", lambda: commit_app(cwd, message)), ("push", lambda: push(cwd))):
        say(f"== ship: {name}")
        ok, line = run()
        say(line)
        if not ok:
            return failed(name, line)
        summary.append(line)

    code, lines = stage("wait", wait)
    if code:
        return failed("wait", lines[-1] if lines else f"make wait exited {code}")
    waited = lines[-1] if lines else ""
    summary.append(waited)
    live, deployed, unknown = LIVE.match(waited), DEPLOYED.match(waited), UNKNOWN.match(waited)
    if unknown and lab.UNKNOWN_URL in waited:
        return end(0, f"ship: v{unknown.group(1)} deployed, but the app URL is unknown: ask the user for it, "
                      f"set APP_URL in lab.env and run make ship again; never compose one")

    code, lines = stage("smoke", smoke)
    summary.extend(lines)
    if code:
        return failed("smoke", first_fail(lines))
    if any(line.startswith("skipped:") for line in lines):
        where = f"v{deployed.group(1)} deployed at {deployed.group(2)}" if deployed else waited
        return end(0, f"ship: {where}, smoke skipped: this machine cannot reach the app; open it in a browser "
                      f"and click an example")
    total = next((line for line in reversed(lines) if SMOKE_TOTAL.match(line)), "smoke passed")
    where = f"v{live.group(1)} live at {live.group(2)}" if live else waited
    return end(0, f"ship: {where}, {total}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
