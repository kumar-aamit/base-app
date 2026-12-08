"""`make smoke`: run every example of each screen (SMOKE_FIRST=1: only the first) against the deployed app."""
import json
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
MIN_WORDS = 6
CITATION = re.compile(r"\[\d+\]")
FILENAME = re.compile(r"[\w./-]+\.[A-Za-z]{1,5}\b")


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


def not_a_label(ref) -> bool:
    ref = str(ref or "").strip()
    return bool(ref) and not re.fullmatch(r"\[\d+\]", ref)


def cited(ref, files: dict[int, str]) -> str:
    ref = str(ref or "").strip()
    if not ref:
        return "no source"
    if not_a_label(ref):
        return f'"{ref}" (not [n])'
    return f"{ref} {files.get(int(ref[1:-1]), '(not listed)')}"


def step_blocks(answer) -> list[tuple[str, list]]:
    if not isinstance(answer, dict):
        return []
    return [(key, value) for key, value in answer.items()
            if isinstance(value, list) and value and all(isinstance(i, dict) and "step" in i for i in value)]


def checklists(answer, sources) -> list[str]:
    """Each checklist block as `  key N: [n] file, ...`, n mapped to the file the reply lists as source n."""
    files = {s["n"]: s["source"] for s in sources or [] if isinstance(s, dict) and "n" in s and "source" in s}
    return [f"  {key} {len(value)}: " + ", ".join(cited(i.get("source"), files) for i in value)
            for key, value in step_blocks(answer)]


def steps(n: int, verb: str) -> str:
    return f"1 step {verb}s" if n == 1 else f"{n} steps {verb}"


def is_json(text: str) -> bool:
    text = text.strip()
    if not text.startswith(("{", "[")):
        return False
    try:
        return isinstance(json.loads(text), (dict, list))
    except ValueError:
        return False


def instruction(step, stems: set[str]) -> str:
    """A step without its citations, file names and the names of the files the reply cites."""
    text = FILENAME.sub(" ", CITATION.sub(" ", str(step or "")))
    for stem in stems:
        text = re.sub(rf"\b{re.escape(stem)}\b", " ", text, flags=re.I)
    return text


def thin_answer(answer, screen: str, sources=None) -> list[str]:
    """What to fix in an answer that cannot explain itself: a text block that is JSON or a few words, or steps
    that are only a number, a citation or a file name, or cite something other than a [n] label."""
    if not isinstance(answer, dict):
        return []
    prompt = f"app/prompts/{screen}.md"
    problems = []
    for key, value in answer.items():
        if not isinstance(value, str):
            continue
        if is_json(value):
            problems.append(f"the {key} text is JSON; change {prompt} to write plain text in the {key} block, "
                            f"not JSON, and keep the reasons")
        elif (words := len(value.split())) < MIN_WORDS:
            size = "is empty" if not words else f"is only {words} word{'' if words == 1 else 's'}"
            problems.append(f"the {key} text {size}, too short to explain anything; change {prompt} so {key} "
                            f"gives the verdict and the reasons for it in plain sentences")
    stems = {Path(s["source"]).stem for s in sources or [] if isinstance(s, dict) and s.get("source")}
    for key, items in step_blocks(answer):
        if bad := sum(not_a_label(i.get("source")) for i in items):
            problems.append(f"{steps(bad, 'cite')} a source in {key} that is not a [n] label; change {prompt} so "
                            f"each step's source is only the [n] of the passage it comes from, or empty")
        if bad := sum(not re.search(r"[A-Za-z]{2}", instruction(i.get("step"), stems)) for i in items):
            problems.append(f"{steps(bad, 'say')} nothing in {key} beyond a number, citation or file name; change "
                            f"{prompt} so each step says in words what to do and puts the [n] only in its source")
    return problems


def fit_fix(error, screen: str) -> str:
    """The prompt change for a live answer that put JSON where the screen wants text."""
    keys = re.findall(r"(\w+) must be text", error) if isinstance(error, str) else []
    if not keys:
        return ""
    blocks = keys[0] if len(keys) == 1 else ", ".join(keys[:-1]) + " and " + keys[-1]
    return (f"; change app/prompts/{screen}.md to write plain text in the {blocks} block"
            f"{'' if len(keys) == 1 else 's'}, not JSON, and keep the reasons")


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
                error = body.get("error", status)
                print(f"FAIL  {where} {error}{fit_fix(error, screen['name'])}")
                continue
            inputs = example_inputs(app_dir, screen["name"], i, label)
            if inputs and (labels_found := repeated(inputs, body.get("answer"))):
                failures += 1
                print(f"FAIL  {where} {repeated_line(labels_found, screen['name'])}")
                continue
            if problems := thin_answer(body.get("answer"), screen["name"], body.get("sources")):
                failures += 1
                for problem in problems:
                    print(f"FAIL  {where} {problem}")
                for line in checklists(body.get("answer"), body.get("sources")):
                    print(line)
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
