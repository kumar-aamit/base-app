"""`make smoke`: run every example of each screen (SMOKE_FIRST=1: only the first) against the deployed app."""
import os
import re
import sys
import time
from pathlib import Path

import httpx

from . import lab
from .identifiers import repeated
from .screens import load_screen

RUN_TIMEOUT = 150.0
PROBE_TIMEOUT = 5.0
PREVIEW = 80


def http_fetch(insecure: bool):
    client = httpx.Client(verify=not insecure, timeout=RUN_TIMEOUT)

    def fetch(method: str, url: str, body: dict | None = None, timeout: float = RUN_TIMEOUT):
        r = client.request(method, url, json=body, timeout=timeout)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"error": f"HTTP {r.status_code}: {r.text[:200]}"}
    return fetch


def preview(answer) -> str:
    """Every score value and the start of the first text block, as the answer gave them."""
    if not isinstance(answer, dict):
        return ""
    scores = [f"{key} {value['value']}" for key, value in answer.items()
              if isinstance(value, dict) and "value" in value]
    text = next((" ".join(v.split()) for v in answer.values() if isinstance(v, str) and v.strip()), "")
    if len(text) > PREVIEW:
        text = text[:PREVIEW - 3].rstrip() + "..."
    return "  ".join(scores + ([f'"{text}"'] if text else []))


def cited(ref, files: dict[int, str]) -> str:
    ref = str(ref or "").strip()
    if not ref:
        return "no source"
    match = re.fullmatch(r"\[(\d+)\]", ref)
    if not match:
        return f'"{ref}" (not [n])'
    return f"{ref} {files.get(int(match.group(1)), '(not listed)')}"


def checklists(answer, sources) -> list[str]:
    """Each checklist block as `  key N: [n] file, ...`, n mapped to the file the reply lists as source n."""
    if not isinstance(answer, dict):
        return []
    files = {s["n"]: s["source"] for s in sources or [] if isinstance(s, dict) and "n" in s and "source" in s}
    lines = []
    for key, value in answer.items():
        if isinstance(value, list) and value and all(isinstance(i, dict) and "step" in i for i in value):
            lines.append(f"  {key} {len(value)}: " + ", ".join(cited(i.get("source"), files) for i in value))
    return lines


def example_inputs(app_dir: Path, screen: str, index: int, label: str) -> dict | None:
    """The example's input values from app/screens, file inputs read from app/; None when they cannot be read."""
    try:
        spec = load_screen(app_dir, screen)
        example = spec.examples[index]
        if example.label != label:
            return None
        values = dict(example.inputs)
        root = Path(app_dir).resolve()
        for field in spec.inputs:
            if field.type == "file" and values.get(field.name):
                path = (root / values[field.name]).resolve()
                ok = root in path.parents and path.is_file()
                values[field.name] = path.read_text(encoding="utf-8", errors="replace") if ok else ""
        return values
    except Exception:
        return None


def repeated_line(labels: list[str], screen: str) -> str:
    """Names the identifiers an answer repeated from its inputs, never their values."""
    names = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
    each = "it is" if len(labels) == 1 else "each is"
    return (f"the answer repeats the {names} from the inputs; change app/prompts/{screen}.md so the answer "
            f"says only whether {each} present, never the value")


def main(url: str | None = None, fetch=None, insecure: bool | None = None, env=None,
         app_dir: Path | None = None) -> int:
    env = os.environ if env is None else env
    app_dir = Path(app_dir or env.get("APP_DIR") or "app")
    url = (url or lab.app_url(env, lab.gitea(env))).rstrip("/")
    if not url:
        print(lab.UNKNOWN_URL)
        return 1
    if insecure is None:
        insecure = lab.insecure(env)
    fetch = fetch or http_fetch(insecure)

    try:
        _, version = fetch("GET", f"{url}/api/version", timeout=PROBE_TIMEOUT)
    except (httpx.HTTPError, OSError):
        print(f"skipped: {url} is not reachable from this machine. make check already ran every example "
              f"against the mock model; open the app in a browser and click an example.")
        return 0
    if config_error := lab.config_error(version):
        print(f"make smoke: the app did not load: {config_error}")
        return 1
    status, screens = fetch("GET", f"{url}/api/screens", timeout=PROBE_TIMEOUT)
    if status != 200:
        print(f"FAIL  {url}/api/screens answered HTTP {status}")
        return 1
    if not screens:
        print("The app has no screens yet.")
        return 1

    first_only = env.get("SMOKE_FIRST", "") == "1"
    ran = failures = skipped = 0
    for screen in screens:
        labels = screen["examples"][:1] if first_only else screen["examples"]
        skipped += len(screen["examples"]) - len(labels)
        for i, label in enumerate(labels):
            ran += 1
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
                continue
            inputs = example_inputs(app_dir, screen["name"], i, label)
            if inputs and (labels_found := repeated(inputs, body.get("answer"))):
                failures += 1
                print(f"FAIL  {where} {repeated_line(labels_found, screen['name'])}")
                continue
            if body["mocked"]:
                how = "mock answer (LLM_MOCK=1 on the server)"
            else:
                model_s = (body["timings"]["model_ms"] or 0) / 1000
                how = f"{body['tier']} model {model_s:.2f} s  {body['model']}"
            seen = preview(body.get("answer"))
            print(f"ok    {where} {total:6.2f} s  {how}" + (f"  {seen}" if seen else ""))
            for line in checklists(body.get("answer"), body.get("sources")):
                print(line)
    print(f"\n{ran} example{'' if ran == 1 else 's'}, {ran - failures} ok"
          + (f", {failures} failed" if failures else ""))
    if skipped:
        print(f"Ran the first example of each screen (SMOKE_FIRST=1); make smoke without it runs the other "
              f"{skipped} too.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
