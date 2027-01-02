"""Run one action of an extension, or a chain of steps, inside the one-shot runner."""

import json
import os
from pathlib import Path
import re
import stat
import tempfile

from ..catalog import TOOLS, validate_options
from ..engine import pentad_file_tool as engine
from ..engine import pentad_tool_core as core
from . import sandbox, store
from .manifest import UNPRINTABLE, ExtensionError

TIMEOUT = 6 * 3600
MAX_REPLY = 8 * 1024 * 1024
MAX_RESULTS = 1000
# These leave out a file they cannot make smaller. In a chain it goes on as it is.
MAY_SKIP = ("image.compress", "pdf.compress", "media.video")


def execute(spec, inputs, text, options, tell=lambda fraction, status="": None):
    """`inputs` are checked paths. Returns what the engine returns for a built-in operation."""
    try:
        return (_chain if spec.steps else _action)(spec, inputs, text, options, tell)
    except ExtensionError as error:
        raise core.ToolError(str(error)) from None


def _typed(spec, options):
    numbers = {field.id for field in spec.fields if field.kind == "integer"}
    return {key: int(value) if key in numbers else value for key, value in options.items()}


def _plain(folder):
    """Refuse anything in the results but files and folders, and drop their special rights."""
    count = 0
    for where, folders, names in os.walk(folder):
        for name in folders + names:
            path, count = Path(where, name), count + 1
            mode = path.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise core.ToolError("The extension returned a link instead of a file")
            if count > MAX_RESULTS:
                raise core.ToolError("The extension returned too many files")
            path.chmod(0o755 if stat.S_ISDIR(mode) else 0o644)


def _name(name):
    name = UNPRINTABLE.sub("", name).lstrip(".").strip()
    return core.split_name(name or "Result")


def _result(job, before, **more):
    outputs = [core.describe(path) for path in job.outputs]
    return {"ok": True, "outputs": outputs, "inputBytes": before,
            "outputBytes": sum(item["sizeBytes"] for item in outputs), **more}


def _action(spec, inputs, text, options, tell):
    for path in inputs:
        if spec.extensions and not path.name.lower().endswith(tuple("." + name for name in spec.extensions)):
            raise core.ToolError(f"{path.name}: this action takes " + ", ".join(spec.extensions))
    missing = spec.missing()
    if missing:
        raise core.ToolError("This action needs " + ", ".join(missing), reason="unavailable")
    options = _typed(spec, options)
    job = core.Job(inputs)
    try:
        with tempfile.TemporaryDirectory(prefix="pentad-tools-") as temporary:
            package = Path(temporary, "extension")
            package.mkdir()
            extension = store.snapshot(spec.extension, package)
            out, data = job.scratch("out"), store.data_folder(spec.extension)
            out.mkdir()
            data.mkdir(parents=True, exist_ok=True)
            places = [(path, f"/in/{index}/{path.name}") for index, path in enumerate(inputs)]
            key = spec.id.partition("/")[2]
            # The same request in a form that a short shell script can use.
            variables = {"PENTAD_ACTION": key, **{
                "PENTAD_" + name: ("1" if value else "") if isinstance(value, bool) else str(value)
                for name, value in options.items()}}
            argv = sandbox.command(package, extension.worker, out, data, places, network=extension.network,
                                   graphics=extension.graphics, variables=variables)
            request = {"protocolVersion": 1, "action": key, "inputs": [place for _, place in places],
                       "options": options, "output": "/out", **({"text": text} if spec.text else {})}
            reply = _talk(argv, request, tell)
        answer = reply.get("text")
        if answer is not None and (not isinstance(answer, str) or len(answer.encode("utf-8", "replace")) > core.MAX_TEXT):
            raise core.ToolError("The extension returned too much text")
        if spec.output == "files":
            _plain(out)
            made = sorted(out.iterdir(), key=lambda path: [int(part) if part.isdigit() else part
                                                           for part in re.split(r"(\d+)", path.name)])
            if not made:
                raise core.ToolError("The extension finished without making a file")
            for path in made:
                job.publish(path, *_name(path.name))
        elif not answer:
            raise core.ToolError("The extension finished without an answer")
        more = {"text": answer} if answer else {}
        if isinstance(reply.get("summary"), str) and reply["summary"].strip():
            more["summary"] = UNPRINTABLE.sub(" ", reply["summary"])[:200]
        return _result(job, sum(path.stat().st_size for path in inputs), **more)
    except BaseException:
        job.discard_outputs()
        raise
    finally:
        job.cleanup()


def _talk(argv, request, tell):
    """Send the request and read the lines that come back. The last answer counts."""
    reply = {}

    def line(text):
        nonlocal reply
        try:
            said = json.loads(text)
        except (ValueError, RecursionError):
            return  # Chatter of the programs it runs.
        if not isinstance(said, dict):
            return
        if "ok" in said:
            reply = said
        elif type(said.get("progress")) in (int, float) and 0 <= said["progress"] <= 1:
            status = said.get("status")
            tell(said["progress"], UNPRINTABLE.sub(" ", status)[:80] if isinstance(status, str) else "")

    try:
        core.run(argv, None, TIMEOUT, stdin=json.dumps(request).encode(), on_line=line, max_output=MAX_REPLY,
                 env={"PATH": sandbox.PATH})  # Keys in the person's environment stay out of reach.
    except core.ToolError:
        if reply.get("ok") is not False:
            raise
    if reply.get("ok", True) is not True:
        reason = reply.get("reason")
        raise core.ToolError(UNPRINTABLE.sub(" ", reason)[:300] if isinstance(reason, str) and reason.strip()
                             else "The extension could not do this")
    return reply


def _chain(spec, inputs, text, _options, tell):
    """Every step works in a folder of its own, and only the last results reach the person."""
    missing = spec.missing()
    if missing:
        raise core.ToolError("This workflow needs " + ", ".join(missing), reason="unavailable")
    job = core.Job(inputs)
    total, files = len(spec.steps), list(inputs)
    try:
        for index, (operation, options) in enumerate(spec.steps):
            step = TOOLS[operation]
            status = f"Step {index + 1} of {total}: {step.label}"

            def inner(fraction, said="", index=index, status=status):
                tell((index + fraction) / total, said or status)

            inner(0)
            folder = job.scratch(f"step-{index + 1}")
            folder.mkdir()
            try:
                files, text = _step(step, files, text, options, folder, inner)
            except core.ToolError as error:
                raise core.ToolError(f"{status}. {error}", reason=error.reason) from None
        before = sum(path.stat().st_size for path in inputs)
        if spec.steps and TOOLS[spec.steps[-1][0]].output == "text":
            return _result(job, before, text=text)
        for path in files:
            if job.work in path.parents:
                job.publish(path, *core.split_name(path.name))
        return _result(job, before, **({} if job.outputs else {"summary": "Nothing to do"}))
    except BaseException:
        job.discard_outputs()
        raise
    finally:
        job.cleanup()


def _step(step, files, text, options, folder, tell):
    options = validate_options(step, options)
    if step.text:
        if not text:
            raise core.ToolError("There is no text to go on with")
        batches = [[]]
    else:
        if not files:
            raise core.ToolError("There are no files to go on with")
        batches = [[path] for path in files] if step.maximum == 1 or step.id in MAY_SKIP else [files]
    made, texts = [], []
    for index, batch in enumerate(batches):
        core.check_cancelled()
        if not step.text and not step.minimum <= len(batch) <= step.maximum:
            raise core.ToolError(f"It takes {step.minimum} to {step.maximum} files and got {len(batch)}")

        def part(fraction, said="", index=index):
            tell((index + fraction) / len(batches), said)

        # Files with the same name would meet in one folder, so each batch has its own.
        place = folder / str(index)
        place.mkdir()
        with core.bind_output(place), core.bind_progress(part):
            if "/" in step.id:
                result = execute(step, batch, text if step.text else None, options, part)
            else:
                result = engine.execute({"operation": step.id, "inputs": [core.file_uri(path) for path in batch],
                                         "options": options})
        outputs = [core.file_path(item["uri"]) for item in result.get("outputs") or []]
        made += outputs or (batch if step.id in MAY_SKIP else [])
        texts.append(result.get("text") or "")
    return made, "\n".join(part for part in texts if part)
