"""The files a lab repo was seeded with, so make check can tell what the harness added outside app/."""
import hashlib
import subprocess
import sys
from pathlib import Path

HASHED = ("catalog/", "examples/", "skills/")
READ_ONLY = {"catalog", "examples", "skills", "platform", "guide-images", ".gitea"}
SKIP_DIRS = {".git", "__pycache__", ".venv", "dist", "memory", ".superpowers", ".pytest_cache"}
SKIP_FILES = {".DS_Store", "lab.env", "MEMORY.md", "platform/PIN", "platform/SEED"}
# Gitea creates each team repo with a README.md before the starter is seeded into it.
SKIP_ROOT_FILES = {"README.md"}
SHOWN = 10


def _keep(rel: str) -> bool:
    parts = rel.split("/")
    return (parts[0] != "app" and rel not in SKIP_FILES | SKIP_ROOT_FILES and parts[-1] not in SKIP_FILES
            and not SKIP_DIRS & set(parts[:-1]) and not rel.endswith(".pyc"))


def repo_files(root: Path) -> list[str]:
    """Every file outside app/, from git when root is a repo's top level (so .gitignore applies)."""
    root = root.resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True,
                             text=True, check=True).stdout.strip()
        if Path(top).resolve() == root:
            out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=root,
                                 capture_output=True, text=True, check=True).stdout
            return sorted(p for p in out.split("\0") if p and (root / p).is_file() and _keep(p))
    except (OSError, subprocess.CalledProcessError):
        pass
    return sorted(rel for p in root.rglob("*") if p.is_file() and _keep(rel := p.relative_to(root).as_posix()))


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root: Path) -> str:
    return "".join(f"{_hash(root / rel)}  {rel}\n" for rel in repo_files(root))


def outside_app(root: Path, seed_file: Path) -> list[str]:
    """Files the harness added outside app/, or changed in catalog/, examples/ or skills/."""
    seeded = {}
    for line in seed_file.read_text(encoding="utf-8").splitlines():
        digest, _, rel = line.partition("  ")
        if rel:
            seeded[rel] = digest
    problems = []
    for rel in repo_files(root):
        top = rel.split("/")[0]
        if rel not in seeded:
            if top in READ_ONLY:
                problems.append(f"{rel} is a new file in {top}/, which is not yours; delete it and keep your app "
                                f"files under app/. Only app/ is yours.")
            else:
                problems.append(f"{rel} is outside app/; move it to app/{rel}. Only app/ is yours.")
        elif rel.startswith(HASHED) and _hash(root / rel) != seeded[rel]:
            problems.append(f"{rel} was changed; only edit app/. Put it back as it was seeded, "
                            f"for example with git checkout <the commit before your change> -- {rel}")
    if len(problems) > SHOWN:
        problems = problems[:SHOWN] + [f"and {len(problems) - SHOWN} more file(s) outside app/; "
                                       f"move or delete them the same way"]
    return problems


if __name__ == "__main__":
    sys.stdout.write(manifest(Path(sys.argv[1])))
