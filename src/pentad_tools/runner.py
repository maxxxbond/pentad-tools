"""Private isolated one-shot process. Stdout: exactly one upstream file result."""

from pathlib import Path
import json
import os
import re
import signal
import sys
from urllib.parse import unquote, urlsplit

# In -I script mode Python intentionally excludes the script directory; only add
# the absolute, installed package root. Never import from the caller's cwd.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pentad_tools.catalog import TOOLS
from pentad_tools.engine import pentad_file_tool as engine


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate request field")
    return data


def validate(data):
    if not isinstance(data, dict) or set(data) - {"operation", "inputs", "options"}:
        raise ValueError("Expected operation, inputs and optional options")
    op = data.get("operation")
    if not isinstance(op, str) or op not in TOOLS:
        raise ValueError("Unsupported standalone operation")
    spec = TOOLS[op]
    inputs = data.get("inputs")
    if not isinstance(inputs, list) or not spec.minimum <= len(inputs) <= spec.maximum:
        raise ValueError(
            f"{spec.label}: select {spec.minimum}–{spec.maximum} local files"
        )
    # Reject ambiguous paths before the engine's URL parser can normalize them.
    for uri in inputs:
        if not isinstance(uri, str) or re.search(r"^ |[\x00-\x1f\x7f?#]|%(?![0-9a-fA-F]{2})", uri):
            raise ValueError("Invalid file URI")
        # Validate before dispatch: the vendored engine uses url2pathname,
        # which behaves differently on malformed percent-encoded UTF-8 by Python version.
        try:
            uri.encode("utf-8", errors="strict")
            unquote(urlsplit(uri).path, errors="strict")
        except UnicodeError:
            raise ValueError("Invalid UTF-8 file URI") from None
    options = data.get("options", {})
    if not isinstance(options, dict) or set(options) - (
        {spec.option} if spec.option else set()
    ):
        raise ValueError("Unsupported options for " + spec.label)
    if spec.option:
        value = options.get(spec.option, spec.choices[0])
        if value not in spec.choices:
            raise ValueError("Unsupported value for " + spec.option)
        options = {spec.option: value}
    return {"operation": op, "inputs": inputs, "options": options}


def bind_panel_parent():
    """Only extension-managed jobs: cancel if the Qt host dies, no orphan helpers."""
    value = os.environ.get("PENTAD_TOOL_PARENT_PID")
    if value is None:
        return
    import ctypes
    if not value.isdecimal() or int(value) <= 1 or os.getppid() != int(value):
        raise engine.Cancelled()
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    if prctl(1, signal.SIGTERM, 0, 0, 0) != 0 or os.getppid() != int(value):
        raise engine.Cancelled()


def main():
    signal.signal(signal.SIGTERM, engine._cancel)
    signal.signal(signal.SIGINT, engine._cancel)
    try:
        bind_panel_parent()
        if sys.argv[1:] != ["--protocol", "1"]:
            raise ValueError("Unsupported protocol; use --protocol 1")
        raw = sys.stdin.buffer.read(engine.MAX_REQUEST + 1)
        if len(raw) > engine.MAX_REQUEST:
            raise ValueError("Request is too large")
        request = validate(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields))
        result = engine.execute(request)
    except engine.Cancelled:
        result = {"ok": False, "cancelled": True, "reason": "Canceled"}
    except (engine.ToolError, ValueError, TypeError, OSError, RecursionError) as err:
        result = {"ok": False, "reason": str(err)[:300] or "Invalid request"}
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
