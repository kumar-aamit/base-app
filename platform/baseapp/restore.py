"""`make restore TO=<checkpoint>`: replace app/ with a ready-made checkpoint, then run the make ship loop.

Without TO it lists the checkpoints and changes nothing. Every checkpoint is a complete app/ folder in catalog/."""
import os
import shutil
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

CHECKPOINTS = {
    "netconf-guard": ("catalog/netconf-guard/checkpoints/start",
                      "the NetConf Guard starter, the app the repo starts with"),
    "trade-ticket-1": ("catalog/trade-ticket-check/checkpoints/step-1",
                       "Trade Ticket Check after prompt 1: the screen, the sample clients and the prompt"),
    "trade-ticket-2": ("catalog/trade-ticket-check/checkpoints/step-2",
                       "Trade Ticket Check after prompt 2: the desk rules and a made-up price snapshot"),
    "trade-ticket-3a": ("catalog/trade-ticket-check/checkpoints/step-3a",
                        "Trade Ticket Check after prompt 3a: three desk policies and the risk score"),
}
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def listing() -> list[str]:
    width = max(map(len, CHECKPOINTS))
    return [f"  make restore TO={name:<{width}}  {what}" for name, (_, what) in CHECKPOINTS.items()]


def replace_app(root: Path, source: Path) -> None:
    """app/ becomes exactly the checkpoint: everything in it is removed first, the folder itself is kept."""
    app = root / "app"
    app.mkdir(exist_ok=True)
    for child in app.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(source, app, ignore=SKIP, dirs_exist_ok=True)


def main(to: str | None = None, env: Mapping[str, str] | None = None, root: Path | None = None,
         ship: Callable[[str], int] | None = None) -> int:
    env = os.environ if env is None else env
    root = Path(root or ".")
    to = (to if to is not None else env.get("TO", "")).strip()
    if not to:
        print("make restore: name a checkpoint with TO; nothing was changed. The checkpoints:")
        print("\n".join(listing()))
        return 0
    if to not in CHECKPOINTS:
        print(f"make restore: there is no checkpoint {to}; nothing was changed. Use one of:")
        print("\n".join(listing()))
        return 1
    folder, what = CHECKPOINTS[to]
    source = root / folder
    if not (source / "app.yaml").is_file():
        print(f"make restore: {folder}/ is missing from this repo; nothing was changed. Ask the lab staff.")
        return 1
    replace_app(root, source)
    print(f"restore: app/ is now {to}, {what}", flush=True)
    if ship is None:
        from . import ship as ship_module
        ship = lambda message: ship_module.main(message, env=env, cwd=str(root))  # noqa: E731
    return ship(f"Restore checkpoint {to}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
