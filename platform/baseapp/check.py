"""`make check`: everything an app must pass before it is pushed."""
import ast
import dataclasses
import logging
import os
import re
import subprocess
import sys
import warnings
from html import unescape
from pathlib import Path

warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")
import jinja2  # noqa: E402
import jinja2.meta  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from .appspec import AppSpecError, load_app_spec
from .config import Settings
from .hookrunner import Ctx, HookError, load_hooks
from .knowledge import TEXT_SUFFIXES
from .pin import tree_hash
from .runner import prompt_env
from .screens import ScreenError, load_screen
from .seed import outside_app

URL = re.compile(r"https?://[^\s\"'<>)\]]+")
WHITE_TEXT_MIN = 4.5
IGNORED_SHOWN = 10


def luminance(hex_color: str) -> float:
    rgb = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_with_white(hex_color: str) -> float:
    return 1.05 / (luminance(hex_color) + 0.05)


def darker(hex_color: str) -> str:
    """The same hue, darkened just enough for white text."""
    rgb = [int(hex_color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    for percent in range(100, -1, -1):
        candidate = "#" + "".join(f"{round(c * percent / 100):02X}" for c in rgb)
        if contrast_with_white(candidate) >= WHITE_TEXT_MIN:
            return candidate
    return "#000000"


def names_in_braces(names) -> str:
    """{{ a }}, {{ b }} and {{ c }}"""
    out = [f"{{{{ {n} }}}}" for n in names]
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def authored_files(app_dir: Path) -> list[Path]:
    files = [app_dir / "app.yaml", app_dir / "hooks.py"]
    files += sorted((app_dir / "screens").glob("*.yaml")) + sorted((app_dir / "prompts").glob("*.md"))
    return [f for f in files if f.is_file()]


def external_urls(app_dir: Path) -> list[str]:
    problems = []
    for f in authored_files(app_dir):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for url in URL.findall(line):
                problems.append(f"app/{f.relative_to(app_dir).as_posix()} line {n}: {url} is an outside "
                                f"address; the app must work with no internet, so remove it")
    return problems


def git_ignored(app_dir: Path) -> set[Path]:
    """Resolved paths of the files under app/ that git ignores; empty when app/ is not in a git repo."""
    root = app_dir.resolve()
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and not {"__pycache__", ".git"} & set(p.parts)]
    if not files:
        return set()
    try:
        result = subprocess.run(["git", "check-ignore", "-z", "--stdin"], cwd=root, capture_output=True,
                                text=True, timeout=30,
                                input="".join(p.relative_to(root).as_posix() + "\0" for p in files))
    except (OSError, subprocess.SubprocessError):
        return set()
    if result.returncode != 0:
        return set()
    return {root / rel for rel in result.stdout.split("\0") if rel}


def ignored_files(app_dir: Path, ignored: set[Path]) -> list[str]:
    """One line per file the app needs that git ignores; dotfiles like .DS_Store and .pyc files are meant to be."""
    problems = []
    for path in sorted(p for p in ignored if not p.name.startswith(".") and p.suffix != ".pyc"):
        rel = f"app/{path.relative_to(app_dir.resolve()).as_posix()}"
        problems.append(f"{rel} is ignored by git, so git push leaves it out and the live app will not have it: "
                        f"add it anyway with git add -f {rel}, or rename it (git check-ignore -v {rel} shows the rule)")
    if len(problems) > IGNORED_SHOWN:
        problems = problems[:IGNORED_SHOWN] + [f"and {len(problems) - IGNORED_SHOWN} more file(s) under app/ "
                                               f"that git ignores; add them the same way"]
    return problems


def empty_knowledge(app_dir: Path, name: str, folder: Path, ignored: set[Path]) -> str | None:
    """A knowledge folder with no document the knowledge search reads; git ignored documents are reported apart."""
    files = [p for p in sorted(folder.rglob("*")) if p.is_file()]
    if any(p.suffix.lower() in TEXT_SUFFIXES for p in files):
        return None
    rel = folder.relative_to(app_dir.resolve()).as_posix()
    head = f"app/screens/{name}.yaml has knowledge: {rel}/ but app/{rel}/ has no .md documents"
    fix = "add at least one .md policy or remove the knowledge line"
    kept = [p for p in files if p not in ignored and p.name != ".DS_Store"]
    if not kept:
        return f"{head}, and git does not commit an empty folder, so the live app will not load: {fix}"
    others = ", ".join(p.relative_to(folder).as_posix() for p in kept)
    return f"{head}, only {others}, so the knowledge search finds nothing: {fix}"


def hook_imports(app_dir: Path) -> list[str]:
    path = app_dir / "hooks.py"
    if not path.is_file():
        return []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        return [f"app/hooks.py line {exc.lineno}: {exc.msg}; fix the Python syntax on that line"]
    problems = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        for name in names:
            top = name.split(".")[0]
            if top not in sys.stdlib_module_names:
                problems.append(f"app/hooks.py line {node.lineno}: {top} is not in the Python standard library; "
                                f"hooks.py can only use the standard library, so remove the import and use "
                                f"csv, json, re, datetime or ctx.data() instead")
    return problems


def hook_tree(app_dir: Path) -> ast.Module | None:
    """hooks.py parsed; an empty module when there is none, None when it does not parse."""
    path = app_dir / "hooks.py"
    if not path.is_file():
        return ast.Module(body=[], type_ignores=[])
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return None


def ctx_attributes() -> list[str]:
    """What a hook can use on ctx: the Ctx fields and its public methods."""
    names = {f.name for f in dataclasses.fields(Ctx)}
    names |= {n for n, v in vars(Ctx).items() if not n.startswith("_") and callable(v)}
    return sorted(names)


def names_loaded(nodes) -> set[str]:
    return {n.id for node in nodes for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def uncalled_functions(tree: ast.Module) -> list[str]:
    """Top-level functions nothing reachable from prepare(ctx) or the module's own code uses."""
    functions = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    roots = [n for n in tree.body if n not in functions.values()]
    if "prepare" in functions:
        roots.append(functions["prepare"])
    for fn in functions.values():
        roots += fn.decorator_list + fn.args.defaults + [d for d in fn.args.kw_defaults if d]
    reached, todo = set(), names_loaded(roots) & set(functions)
    while todo:
        name = todo.pop()
        reached.add(name)
        todo |= (names_loaded(functions[name].body) & set(functions)) - reached
    return [name for name in functions if name != "prepare" and name not in reached]


def hook_structure(tree: ast.Module) -> list[str]:
    """prepare(ctx) exists, every other function is used, and ctx is used only for what Ctx has."""
    problems = []
    defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    defined |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    defined |= {(a.asname or a.name) for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names}
    uncalled = uncalled_functions(tree)
    them = "it" if len(uncalled) == 1 else "them"
    if "prepare" not in defined and uncalled:
        problems.append(f"app/hooks.py has no prepare(ctx), the only function the platform runs, so "
                        f"{', '.join(uncalled)} never {'runs' if len(uncalled) == 1 else 'run'}: add a "
                        f"prepare(ctx) function that calls {them} and returns a dict of names for the prompt")
    elif "prepare" not in defined:
        problems.append("app/hooks.py has no prepare(ctx), the only function the platform runs: add a prepare(ctx) "
                        "function that returns a dict of names for the prompt, or delete app/hooks.py")
    elif uncalled:
        problems.append(f"app/hooks.py defines {', '.join(uncalled)} but nothing calls {them}; the platform only "
                        f"runs prepare(ctx): call {them} from prepare or delete {them}")

    has = ctx_attributes()
    seen, bad = set(), []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = [a.arg for a in fn.args.posonlyargs + fn.args.args]
        names = {p for p in params if p == "ctx"}
        if fn.name == "prepare" and fn in tree.body and params:
            names.add(params[0])
        uses = [n for n in ast.walk(fn) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id in names and isinstance(n.ctx, ast.Load) and n.attr not in has]
        for node in sorted(uses, key=lambda n: (n.lineno, n.col_offset)):
            if node.attr not in seen:
                seen.add(node.attr)
                bad.append((node.lineno, f"{node.value.id}.{node.attr}"))
    for line, used in sorted(bad):
        problems.append(f"app/hooks.py line {line} uses {used}, which does not exist; ctx has {', '.join(has)}: "
                        f"use ctx.inputs[\"<input name>\"] for an input or ctx.data(\"<file>.csv\") for a file "
                        f"in app/data/")
    return problems


def hook_strings(tree: ast.Module) -> set[str]:
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def prompt_variables(env: jinja2.Environment, app_dir: Path, name: str) -> tuple[set[str] | None, str | None]:
    """The names a prompt uses, or None and the problem when it is missing (already reported) or broken."""
    path = app_dir / "prompts" / f"{name}.md"
    if not path.is_file():
        return None, None
    try:
        return jinja2.meta.find_undeclared_variables(env.parse(path.read_text(encoding="utf-8"))), None
    except jinja2.TemplateSyntaxError as exc:
        return None, (f"app/prompts/{name}.md line {exc.lineno}: {exc.message}; fix the Jinja2 there: names go "
                      f"in {{{{ name }}}}, conditions in {{% if name %}}...{{% endif %}}")


def prepare_keys(tree: ast.Module) -> list[str]:
    """The string keys of the dict literals prepare(ctx) returns; a return of anything else is skipped."""
    keys = []
    for fn in tree.body:
        if not (isinstance(fn, ast.FunctionDef) and fn.name == "prepare"):
            continue
        nodes = list(ast.iter_child_nodes(fn))
        while nodes:
            node = nodes.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
                keys += [k.value for k in node.value.keys
                         if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value not in keys]
            nodes.extend(ast.iter_child_nodes(node))
    return sorted(keys)


def unused_hook_keys(keys: list[str], used: dict[str, set[str]]) -> str | None:
    """One line naming every prepare(ctx) key that no prompt uses."""
    unused = [key for key in keys if not any(key in u for u in used.values())]
    if not unused or not used:
        return None
    prompts = " and ".join(f"app/prompts/{name}.md" for name in used)
    them = "it" if len(unused) == 1 else "them"
    where = "the prompt" if len(used) == 1 else f"the prompt that needs {them}"
    return (f"{prompts} never {'uses' if len(used) == 1 else 'use'} {', '.join(unused)} from prepare(ctx): "
            f"add {names_in_braces(unused)} to {where}, or stop returning {them}")


def unused_inputs(name: str, inputs, used: set[str], in_hooks: set[str]) -> str | None:
    """One line naming every input of a screen that neither its prompt nor hooks.py uses."""
    unused = [spec.name for spec in inputs if spec.name not in used and spec.name not in in_hooks]
    if not unused:
        return None
    if len(unused) == 1:
        what, them = f"the input {unused[0]}", "it"
    else:
        what, them = f"the inputs {', '.join(unused)}", "them"
    return (f"app/prompts/{name}.md never uses {what}, so the model never sees {them}: "
            f"add {names_in_braces(unused)} to the prompt")


def literal_newlines(name: str, screen) -> list[str]:
    """Textarea example values written as one line with \\n text, which YAML keeps as backslash and n."""
    problems = []
    for i, ex in enumerate(screen.examples):
        for spec in screen.inputs:
            value = ex.inputs.get(spec.name, "")
            if spec.type == "textarea" and "\n" not in value and value.count("\\n") >= 2:
                problems.append(f"app/screens/{name}.yaml examples[{i}] ({ex.label}) input {spec.name} has literal "
                                f"\\n instead of line breaks, so the app sees one line: write it as a YAML block, "
                                f"{spec.name}: | with one line per field")
    return problems


def example_fix(name: str, index: int, screen, error: str) -> str | None:
    """What to change when an example fails to run in make check; None when the error already says."""
    where = f"app/screens/{name}.yaml examples[{index}]"
    if error.startswith("the answer did not fit the screen"):
        texts = re.findall(r"(\w+) must be text", error)
        plain = f"; don't write JSON or fields in {', '.join(texts)}, only plain text" if texts else ""
        return f"make the mock in {where} match the answer blocks{plain}"
    if error.endswith(" is required"):
        spec = next((s for s in screen.inputs if s.label == error[:-len(" is required")]), None)
        if spec:
            return f"add {spec.name}: to the inputs of {where}, or give that input optional: true"
    if error.startswith("example file "):
        return f"add that file under app/data/, or change the path in {where}"
    if clash := re.search(r"prepare\(ctx\) returned (\w+).*, which is already an input name", error):
        key = clash.group(1)
        return (f"keep the inputs and examples in app/screens/{name}.yaml as they are and rename only {key} in "
                f"what prepare(ctx) returns, for example to hook_{key}, with {{{{ hook_{key} }}}} in "
                f"app/prompts/{name}.md; a value prepare(ctx) returns needs no input or example value")
    if "must return a dict" in error:
        return "return a dict like {'name': value} from prepare(ctx)"
    if error.startswith("app/hooks.py"):
        return f"fix app/hooks.py at that line so prepare(ctx) works with the inputs of {where}"
    if error.startswith(f"app/prompts/{name}.md: ") and "; use one of" in error:
        return None
    return f"fix what that names so {where} runs"


def bad_citations(screen, result: dict) -> list[str]:
    found = len(result["sources"])
    bad = []
    for block in screen.answer:
        if block.kind != "checklist":
            continue
        for item in result["answer"].get(block.key) or []:
            ref = str(item.get("source") or "")
            match = re.fullmatch(r"\[(\d+)\]", ref.strip())
            if ref.strip() and (not match or not 1 <= int(match.group(1)) <= found):
                bad.append(ref)
    return bad


def citation_fix(name: str, index: int, bad: list[str], sources: list[dict]) -> str:
    """How the mock's passages are numbered for this example, the same as live, and a step that cites one."""
    where = f"app/screens/{name}.yaml examples[{index}]"
    refs = ", ".join(f'"{ref}"' for ref in dict.fromkeys(bad))
    if not sources:
        return (f'mock cites {refs} but the knowledge search finds no passage for this example; set every '
                f'source in {where} to ""')
    listed = ", ".join(f"[{s['n']}] {s['source']}" + (f" ({s['heading']})" if s.get("heading") else "")
                       for s in sources)
    named = next((s["n"] for s in sources for ref in bad if s["source"] in ref), sources[0]["n"])
    return (f"mock cites {refs}, but a source must be only [n], one of [1] to [{len(sources)}]; this example's "
            f"search numbers its passages, in the same order as the live app: {listed}; set each step's source "
            f'in {where} to the [n] of its passage (steps from one passage share its [n]) or "", like '
            f'steps: [{{step: "One action from that passage", source: "[{named}]"}}]')


def default_platform_dir() -> Path | None:
    if os.environ.get("PLATFORM_DIR"):
        return Path(os.environ["PLATFORM_DIR"])
    candidate = Path(__file__).resolve().parent.parent
    return candidate if (candidate / "PIN").is_file() else None


def main(app_dir: Path | None = None, platform_dir: Path | None = None) -> int:
    logging.getLogger("baseapp").disabled = True
    from .main import create_app

    app_dir = Path(app_dir or os.environ.get("APP_DIR", "app"))
    platform_dir = platform_dir or default_platform_dir()
    failures = skipped = 0

    def ok(what):
        print(f"ok    {what}")

    def note(what):
        print(f"note  {what}")

    def fail(what):
        nonlocal failures
        failures += 1
        print(f"FAIL  {what}")

    if platform_dir is not None and not (platform_dir / "PIN").is_file():
        print("skip  platform/PIN not found, so platform/ is not compared; lab users' repos get one when seeded")
    elif platform_dir is not None:
        pin = (platform_dir / "PIN").read_text().strip()
        if tree_hash(platform_dir / "baseapp") == pin:
            ok("platform/ is unchanged")
        else:
            fail("platform/ was changed; only edit app/. Restore it with: git checkout -- platform/")
        if (platform_dir / "SEED").is_file():
            stray = outside_app(platform_dir.resolve().parent, platform_dir / "SEED")
            for problem in stray:
                fail(problem)
            if not stray:
                ok("nothing was added or changed outside app/")
        else:
            print("skip  platform/SEED not found, so files outside app/ are not checked")

    def skip(what):
        nonlocal skipped
        skipped += 1
        print(f"skip  {what} skipped: fix the above first")

    for problem in external_urls(app_dir):
        fail(problem)
    ignored = git_ignored(app_dir)
    for problem in ignored_files(app_dir, ignored):
        fail(problem)
    import_problems = hook_imports(app_dir)
    for problem in import_problems:
        fail(problem)
    tree = hook_tree(app_dir)
    if tree is not None and (app_dir / "hooks.py").is_file():
        for problem in hook_structure(tree):
            fail(problem)

    # Every independent check runs and reports; a check runs only once what it depends on loaded.
    try:
        spec = load_app_spec(app_dir)
        bad_fields = frozenset()
    except AppSpecError as exc:
        for problem in exc.problems:
            fail(problem)
        spec, bad_fields = exc.spec, exc.bad
    names = tuple(dict.fromkeys(spec.screens)) if spec is not None and "screens" not in bad_fields else None
    if names is None:
        skip("screens, prompts and examples")

    screens, inputs = {}, {}
    for name in names or ():
        try:
            screens[name] = load_screen(app_dir, name)
            inputs[name] = screens[name].inputs
        except ScreenError as exc:
            for problem in exc.problems:
                fail(problem)
            inputs[name] = exc.inputs

    hooks_load = not import_problems
    if hooks_load:
        try:
            load_hooks(app_dir)
        except HookError as exc:
            fail(f"{exc}; fix that line so app/hooks.py loads")
            hooks_load = False
    loaded = names is not None and not bad_fields and len(screens) == len(names) and hooks_load
    if loaded:
        ok(f"app.yaml and {len(screens)} screen file(s) load")
    for name, screen in screens.items():
        if not screen.examples:
            fail(f"{name}: add at least one example to app/screens/{name}.yaml so the screen can be tried")
        for problem in literal_newlines(name, screen):
            fail(problem)
        if screen.knowledge and (problem := empty_knowledge(app_dir, name, screen.knowledge, ignored)):
            fail(problem)

    env = prompt_env(app_dir)
    used = {}
    for name in names or ():
        used[name], problem = prompt_variables(env, app_dir, name)
        if problem:
            fail(problem)

    blocked = {}
    for name in names or ():
        if inputs[name] is None or used[name] is None or tree is None:
            blocked[name] = ["input-use check"]
        elif problem := unused_inputs(name, inputs[name], used[name], hook_strings(tree)):
            fail(problem)

    keys = prepare_keys(tree) if tree is not None else None
    if keys is None or (keys and names is None) or (keys and any(u is None for u in used.values())):
        skip("app/hooks.py: the check that the prompts use every name prepare(ctx) returns")
    elif problem := unused_hook_keys(keys, used):
        fail(problem)

    if spec is not None and "brand" not in bad_fields:
        ratio = contrast_with_white(spec.brand)
        if ratio >= WHITE_TEXT_MIN:
            ok(f"brand {spec.brand} is readable under white text ({ratio:.1f}:1)")
        else:
            fail(f'app/app.yaml: brand {spec.brand} is too light for white text ({ratio:.1f}:1, needs '
                 f'{WHITE_TEXT_MIN}:1); use a darker color, like brand: "{darker(spec.brand)}", the same hue darkened')

    settings = Settings.from_env({**os.environ, "APP_DIR": str(app_dir), "LLM_MOCK": "1"})
    client = TestClient(create_app(settings)) if loaded else None
    for name in names or ():
        if client is None or used[name] is None:
            skip(f"{name}: " + " and ".join(blocked.get(name, []) + ["examples"]))
            continue
        screen = screens[name]
        page = client.get(f"/s/{name}")
        if page.status_code != 200:
            fail(f"{name}: the screen page /s/{name} answered HTTP {page.status_code}; fix app/screens/{name}.yaml "
                 f"and its entry under screens: in app/app.yaml")
        for i, ex in enumerate(screen.examples):
            r = client.post(f"/api/screens/{name}/run", json={"example": i})
            html = client.post(f"/s/{name}/run", data={"example": str(i)})
            if r.status_code != 200:
                error = r.json().get("error", r.text)
                fix = example_fix(name, i, screen, error)
                fail(f'{name}: example "{ex.label}": {error}' + (f"; {fix}" if fix else ""))
            elif html.status_code != 200 or "notice-fail" in html.text:
                shown = re.search(r"notice-fail.*?</strong>\s*(.*?)\s*</div>", html.text, re.S)
                why = f": {unescape(shown.group(1))}" if shown else ""
                fail(f'{name}: example "{ex.label}" did not render; HTTP {html.status_code}{why}; '
                     f'fix app/screens/{name}.yaml examples[{i}]')
            else:
                ok(f'{name}: example "{ex.label}" runs and renders')
                if bad := bad_citations(screen, r.json()):
                    note(f'{name}: example "{ex.label}": {citation_fix(name, i, bad, r.json()["sources"])}')
    return finish(failures, skipped)


def finish(failures: int, skipped: int = 0) -> int:
    if failures:
        what = "1 problem: fix it" if failures == 1 else f"{failures} problems: fix them all"
        then = f"; the {skipped} skipped check(s) run then" if skipped else ""
        print(f"\n{what}, then run make check again{then}.")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
