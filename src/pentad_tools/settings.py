"""The two choices Tools remembers: how it opens, and its appearance mode."""

import json
import os
from pathlib import Path

from .theme import MODES

PLACES = ("panel", "window")
PLACE_LABELS = {"panel": "Side panel", "window": "Window"}
DEFAULTS = {"open": "panel", "appearance": "system"}
ALLOWED = {"open": PLACES, "appearance": MODES}


def path():
    base = os.environ.get("XDG_CONFIG_HOME", "")
    return Path(base if os.path.isabs(base) else Path.home() / ".config") / "pentad-tools" / "settings.json"


def load():
    """Unknown or damaged values fall back one by one to the defaults."""
    try:
        with path().open("rb") as file:
            saved = json.loads(file.read(4096))
    except (OSError, ValueError, RecursionError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {key: saved[key] if isinstance(saved.get(key), str) and saved[key] in ALLOWED[key] else value
            for key, value in DEFAULTS.items()}


def save(**changes):
    """Write the whole file beside the old one, then swap. False if it cannot."""
    values = {**load(), **changes}
    target = path()
    part = target.with_name(f".settings-{os.getpid()}.json")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps(values, indent=2) + "\n")
        part.replace(target)
        return True
    except OSError:
        part.unlink(missing_ok=True)
        return False
