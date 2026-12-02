"""`make smoke`: run the first example of each screen (SMOKE_ALL=1: every example) against the deployed app."""
import os
import sys
import time

import httpx

from . import lab

RUN_TIMEOUT = 150.0
PROBE_TIMEOUT = 5.0


def http_fetch(insecure: bool):
    client = httpx.Client(verify=not insecure, timeout=RUN_TIMEOUT)

    def fetch(method: str, url: str, body: dict | None = None, timeout: float = RUN_TIMEOUT):
        r = client.request(method, url, json=body, timeout=timeout)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"error": f"HTTP {r.status_code}: {r.text[:200]}"}
    return fetch


def main(url: str | None = None, fetch=None, insecure: bool | None = None, env=None) -> int:
    env = os.environ if env is None else env
    url = (url or lab.app_url(env, lab.gitea(env))).rstrip("/")
    if not url:
        print(lab.UNKNOWN_URL)
        return 1
    if insecure is None:
        insecure = lab.insecure(env)
    fetch = fetch or http_fetch(insecure)

    try:
        fetch("GET", f"{url}/api/version", timeout=PROBE_TIMEOUT)
    except (httpx.HTTPError, OSError):
        print(f"skipped: {url} is not reachable from this machine. make check already ran every example "
              f"against the mock model; open the app in a browser and click an example.")
        return 0
    status, screens = fetch("GET", f"{url}/api/screens", timeout=PROBE_TIMEOUT)
    if status != 200:
        print(f"FAIL  {url}/api/screens answered HTTP {status}")
        return 1
    if not screens:
        print("The app has no screens yet.")
        return 1

    every = env.get("SMOKE_ALL", "") == "1"
    failures = skipped = 0
    for screen in screens:
        labels = screen["examples"] if every else screen["examples"][:1]
        skipped += len(screen["examples"]) - len(labels)
        for i, label in enumerate(labels):
            where = f"{screen['name']:<14} {label[:30]:<30}"
            started = time.perf_counter()
            try:
                status, body = fetch("POST", f"{url}/api/screens/{screen['name']}/run", {"example": i})
            except (httpx.HTTPError, OSError) as exc:
                status, body = None, {"error": f"no answer within {RUN_TIMEOUT:g} s" if isinstance(
                    exc, httpx.TimeoutException) else str(exc)}
            total = time.perf_counter() - started
            if status != 200:
                failures += 1
                print(f"FAIL  {where} {body.get('error', status)}")
            elif body["mocked"]:
                print(f"ok    {where} {total:6.2f} s  mock answer (LLM_MOCK=1 on the server)")
            else:
                model_s = (body["timings"]["model_ms"] or 0) / 1000
                print(f"ok    {where} {total:6.2f} s  {body['tier']} model {model_s:.2f} s  {body['model']}")
    print("\nEvery example run answered." if not failures else f"\n{failures} example(s) failed.")
    if skipped:
        print(f"Ran the first example of each screen; SMOKE_ALL=1 make smoke runs the other {skipped} too.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
