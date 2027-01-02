"""Private isolated one-shot process. Stdout: exactly one upstream file result."""

from pathlib import Path
import json
import signal
import sys

# In -I script mode Python intentionally excludes the script directory; only add
# the absolute, installed package root. Never import from the caller's cwd.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pentad_tools.catalog import TOOLS, validate_options
from pentad_tools.engine import pentad_file_tool as engine


def validate(data):
    if not isinstance(data, dict) or set(data) - {"operation", "inputs", "options", "text"}:
        raise ValueError("Expected operation, inputs and optional options")
    op = data.get("operation")
    if not isinstance(op, str) or op not in TOOLS:
        raise ValueError("Unsupported standalone operation")
    spec = TOOLS[op]
    inputs = data.get("inputs")
    text = data.get("text")
    if "text" in data and (
        op != "checksum" and not spec.text or not isinstance(text, str) or len(text.encode("utf-8")) > engine.MAX_TEXT
    ):
        raise ValueError("Text is only supported by checksum and text actions, up to 256 KiB")
    if spec.text and not (text or "").strip():
        raise ValueError(f"{spec.label}: enter a text")
    minimum = 0 if op == "checksum" and text is not None else spec.minimum
    if not isinstance(inputs, list) or not minimum <= len(inputs) <= spec.maximum:
        raise ValueError(
            f"{spec.label}: select {minimum}–{spec.maximum} local files"
        )
    options = validate_options(spec, data.get("options", {}))
    return {"operation": op, "inputs": inputs, "options": options,
            **({"text": text} if text is not None else {})}


def run_extension(data, progress):
    """An operation with a slash in its name belongs to an extension."""
    from pentad_tools import extensions
    from pentad_tools.extensions.run import execute

    extensions.refresh()
    request = validate(data)
    inputs, _ = engine.read_inputs(request["inputs"])

    def tell(fraction, status=""):
        if progress:
            print(json.dumps({"progress": fraction, "status": status}), file=sys.stderr, flush=True)

    return execute(TOOLS[request["operation"]], inputs, request.get("text"), request["options"], tell)


def main():
    signal.signal(signal.SIGTERM, engine._cancel)
    signal.signal(signal.SIGINT, engine._cancel)
    try:
        if sys.argv[1:3] != ["--protocol", "1"] or sys.argv[3:] not in ([], ["--progress"]):
            raise ValueError("Unsupported protocol; use --protocol 1")
        raw = sys.stdin.buffer.read(engine.MAX_REQUEST + 1)
        if len(raw) > engine.MAX_REQUEST:
            raise ValueError("Request is too large")
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict) and "/" in str(data.get("operation")):
            result = run_extension(data, bool(sys.argv[3:]))
        else:
            result = engine.execute(validate(data))
    except engine.Cancelled:
        result = {"ok": False, "cancelled": True, "reason": "Canceled"}
    except (engine.ToolError, ValueError, TypeError, OSError, RecursionError) as err:
        result = {"ok": False, "reason": str(err)[:300] or "Invalid request"}
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
