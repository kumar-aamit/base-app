import os
import pty
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MESSAGE = ("make dev: this starts a server that never exits and is for a person at a terminal; "
           "make check already runs every example and make smoke checks the live app")


def fake_python(tmp_path: Path) -> tuple[Path, Path]:
    """A stand-in for .venv/bin/python that records its arguments instead of starting uvicorn."""
    record = tmp_path / "started"
    py = tmp_path / "python"
    py.write_text(f'#!/bin/sh\necho "$@" > {record}\n')
    py.chmod(0o755)
    return py, record


def make_dev(py: Path, stdin, **env) -> subprocess.CompletedProcess:
    return subprocess.run(["make", "-s", "dev", f"PY={py}"], cwd=ROOT, stdin=stdin, capture_output=True,
                          text=True, timeout=10, env={**os.environ, **env})


def test_without_a_terminal_it_explains_and_exits(tmp_path):
    py, record = fake_python(tmp_path)
    r = make_dev(py, subprocess.DEVNULL)
    assert r.returncode == 0
    assert r.stdout.strip() == MESSAGE
    assert not record.exists()


def test_dev_force_starts_the_server_without_a_terminal(tmp_path):
    py, record = fake_python(tmp_path)
    r = make_dev(py, subprocess.DEVNULL, DEV_FORCE="1")
    assert r.returncode == 0
    assert MESSAGE not in r.stdout
    assert record.read_text().startswith("-m uvicorn baseapp.main:app")


def test_a_terminal_starts_the_server(tmp_path):
    py, record = fake_python(tmp_path)
    leader, follower = pty.openpty()
    try:
        r = make_dev(py, follower)
    finally:
        os.close(leader)
        os.close(follower)
    assert r.returncode == 0
    assert MESSAGE not in r.stdout
    assert "--reload" in record.read_text()
