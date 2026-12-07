"""What make wait and make smoke share: the team's Gitea repo and the app URL. Standard library only."""
import json
import re
import ssl
import subprocess
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

UNKNOWN_URL = ("The app URL is unknown: APP_URL is not in lab.env and the repo has no APP_URL variable. "
               "Ask the user for it; never compose one from the team number, namespace or cluster.")


def insecure(env: Mapping[str, str]) -> bool:
    return env.get("INSECURE_TLS", "1") == "1"


def fetch_json(url: str, token: str = "", insecure: bool = True, timeout: float = 10) -> dict:
    headers = {"Accept": "application/json"} | ({"Authorization": f"token {token}"} if token else {})
    context = ssl._create_unverified_context() if insecure else None
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout, context=context) as r:
        return json.load(r)


def config_error(version) -> str:
    """Why the app did not load, from its /api/version body, on one line; "" when it loaded."""
    error = version.get("config_error") if isinstance(version, dict) else None
    return "; ".join(line.strip() for line in str(error or "").splitlines() if line.strip())


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()


def repo_path(remote: str) -> str:
    """owner/name from a clone URL: https://gitea.example.com/admin/team-7.git → admin/team-7."""
    match = re.search(r"[/:]([^/:]+)/([^/]+?)(?:\.git)?/?$", remote.strip())
    return f"{match.group(1)}/{match.group(2)}" if match else ""


@dataclass(frozen=True)
class Gitea:
    api: str
    fetch: Callable[[str], dict]


def gitea(env: Mapping[str, str], remote: str | None = None, fetch: Callable[[str], dict] | None = None) -> Gitea | None:
    """The repo's Gitea API when GITEA_INSTANCE_URL and GITEA_TOKEN are set, as on the lab machine."""
    base, token = env.get("GITEA_INSTANCE_URL", "").strip().rstrip("/"), env.get("GITEA_TOKEN", "").strip()
    repo = repo_path(git("remote", "get-url", "origin") if remote is None else remote)
    if not (base and token and repo):
        return None
    return Gitea(f"{base}/api/v1/repos/{repo}", fetch or (lambda url: fetch_json(url, token, insecure(env))))


def app_url(env: Mapping[str, str], repo: Gitea | None) -> str:
    """The repo's APP_URL Actions variable, set by the lab from the real route, else APP_URL from lab.env, else ""."""
    url = ""
    if repo is not None:
        try:
            url = str(repo.fetch(f"{repo.api}/actions/variables/APP_URL").get("data") or "").strip()
        except (OSError, ValueError):
            url = ""
    return (url or env.get("APP_URL", "").strip()).rstrip("/")
