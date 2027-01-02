"""Read the `pentadTools` part of a manifest.json into catalog entries."""

from dataclasses import dataclass, field as item
import json
import re

from ..catalog import TOOLS, Field, Tool, validate_options
from . import sandbox

ID = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*")
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")
WORKER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*")
SUFFIX = re.compile(r"[a-z0-9]{1,12}(?:\.[a-z0-9]{1,12})?")
COMMAND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
# Line breaks, control characters and marks that turn the reading direction.
UNPRINTABLE = re.compile("[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")
ICONS = ("extension", "audio-file", "compress", "content-cut", "fingerprint", "folder-zip", "gif-box",
         "image", "link", "lock", "movie", "ocr", "palette", "picture-as-pdf", "qr-code-2", "short-text",
         "swap-horiz", "tag", "text-snippet")
MAX_MANIFEST = 256 * 1024
MAX_STEPS = 20


class ExtensionError(Exception):
    """Something a person can read and act on."""


@dataclass(frozen=True)
class ExtensionTool(Tool):
    """An action of an extension, or a chain of steps that needs no code at all."""

    extension: str = ""
    name: str = ""
    verb: str = ""
    purpose: str = ""
    symbol: str = "extension"
    result: str = "files"
    steps: tuple = ()

    @property
    def output(self):
        return self.result

    def missing(self, availability=None, *, values=None, names=()):
        if not self.steps:
            lacking = [] if sandbox.works() else ["bubblewrap"]
            return lacking + [name for name in self.requires if sandbox.find(name) is None]
        lacking = []
        for operation, options in self.steps:
            step = TOOLS.get(operation)
            if step is None:
                lacking.append("the extension " + operation.partition("/")[0])
            else:
                lacking += step.missing(values=options)
        return list(dict.fromkeys(lacking))


@dataclass(frozen=True)
class Extension:
    id: str
    name: str
    version: str
    tools: tuple
    worker: str = ""
    network: bool = False
    graphics: bool = False
    programs: tuple = item(default=())

    def access(self):
        """What it may do, in the words the person decides by."""
        if not self.worker:
            return ["Has no code of its own. It only runs tools you already have."]
        lines = ["Opens only the files you give it, and cannot change them."]
        lines.append("Uses the internet, so it could send those files or texts away."
                     if self.network else "Has no access to the internet.")
        if self.graphics:
            lines.append("Uses the graphics card.")
        if self.programs:
            lines.append("Uses these programs: " + ", ".join(self.programs) + ".")
        return lines


def need(test, message):
    if not test:
        raise ExtensionError(message)


def only(data, where, *keys):
    need(isinstance(data, dict), f"{where} must be an object")
    extra = sorted(set(data) - set(keys))
    need(not extra, f"{where}.{extra[0] if extra else ''} is not supported")


def words(value, where, limit=64):
    need(isinstance(value, str) and value.strip() == value and 0 < len(value) <= limit
         and not UNPRINTABLE.search(value), f"{where} must be a text of 1 to {limit} characters on one line")
    return value


def flag(data, key, where):
    value = data.get(key, False)
    need(type(value) is bool, f"{where}.{key} must be true or false")
    return value


def whole(value, where, low, high):
    need(type(value) is int and low <= value <= high, f"{where} must be a whole number from {low} to {high}")
    return value


def option(data, where):
    """One field, written the way a Pentad widget writes its settingsFields."""
    only(data, where, "key", "kind", "label", "help", "default", "options", "min", "max", "required", "showWhen")
    key, kind = data.get("key"), data.get("kind")
    need(isinstance(key, str) and KEY.fullmatch(key), f"{where}.key must be letters and digits")
    need(kind in ("select", "boolean", "text", "integer"), f"{where}.kind must be select, boolean, text or integer")
    entry = {"label": words(data.get("label"), where + ".label"), "required": flag(data, "required", where)}
    if "help" in data:
        entry["hint"] = words(data["help"], where + ".help", 120)
    if "showWhen" in data:
        rule = data["showWhen"]
        only(rule, where + ".showWhen", "key", "equals")
        need(isinstance(rule.get("key"), str) and isinstance(rule.get("equals"), (str, bool)),
             f"{where}.showWhen needs a key and the value it equals")
        entry["when"] = (rule["key"], rule["equals"])
    default = data.get("default")
    if kind == "select":
        choices = data.get("options")
        need(isinstance(choices, list) and 1 <= len(choices) <= 60, f"{where}.options must hold 1 to 60 choices")
        texts = []
        for index, choice in enumerate(choices):
            at = f"{where}.options[{index}]"
            only(choice, at, "value", "label")
            texts.append((words(choice.get("value"), at + ".value"), words(choice.get("label"), at + ".label")))
        values = tuple(value for value, _ in texts)
        need(len(set(values)) == len(values), f"{where}.options repeats a value")
        default = values[0] if default is None else default
        need(default in values, f"{where}.default is not one of the options")
        return Field(key, "choice", values, default, texts=tuple(texts), **{**entry, "required": True})
    if kind == "boolean":
        default = False if default is None else default
        need(type(default) is bool, f"{where}.default must be true or false")
        return Field(key, "boolean", default=default, **entry)
    if kind == "integer":
        bounds = {}
        for name, target in (("min", "low"), ("max", "high")):
            if name in data:
                bounds[target] = whole(data[name], f"{where}.{name}", -999_999_999, 999_999_999)
        if default is not None:
            whole(default, where + ".default", bounds.get("low", -999_999_999), bounds.get("high", 999_999_999))
        return Field(key, "integer", default="" if default is None else str(default), **bounds, **entry)
    default = "" if default is None else default
    need(isinstance(default, str) and len(default) <= 2000 and not UNPRINTABLE.search(default),
         f"{where}.default must be a text on one line")
    return Field(key, "text", default=default, **entry)


def common(data, where, owner, seen, name):
    key = data.get("id")
    need(isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", key), f"{where}.id must be lower-case words")
    need(key not in seen, f"{where}.id is used twice")
    seen.add(key)
    title = words(data.get("title"), where + ".title", 40)
    symbol = data.get("icon", "extension")
    need(symbol in ICONS, f"{where}.icon must be one of: " + ", ".join(ICONS))
    return {"id": f"{owner}/{key}", "label": title, "extension": owner, "name": name, "symbol": symbol,
            "verb": words(data.get("verb", "Run"), where + ".verb", 24),
            "purpose": words(data["purpose"], where + ".purpose", 80) if "purpose" in data else title}


def action(data, where, owner, programs, seen, name):
    only(data, where, "id", "title", "verb", "purpose", "icon", "input", "accepts", "minimum", "maximum",
         "output", "options")
    entry = common(data, where, owner, seen, name)
    source, result = data.get("input", "files"), data.get("output", "files")
    need(source in ("files", "text"), f"{where}.input must be files or text")
    need(result in ("files", "text"), f"{where}.output must be files or text")
    accepts = data.get("accepts", [])
    need(isinstance(accepts, list) and len(accepts) <= 64
         and all(isinstance(name, str) and SUFFIX.fullmatch(name) for name in accepts),
         f"{where}.accepts must list file endings such as png, without the dot")
    if source == "text":
        need(not {"accepts", "minimum", "maximum"} & set(data), f"{where} takes a text, so it cannot limit files")
        low = high = 0
    else:
        low = whole(data.get("minimum", 1), where + ".minimum", 1, 100)
        high = whole(data.get("maximum", 100), where + ".maximum", low, 100)
    options = data.get("options", [])
    need(isinstance(options, list) and len(options) <= 24, f"{where}.options must hold up to 24 fields")
    fields = tuple(option(field, f"{where}.options[{index}]") for index, field in enumerate(options))
    keys = [field.id for field in fields]
    need(len(set(keys)) == len(keys), f"{where}.options repeats a key")
    for field in fields:
        need(not field.when or field.when[0] in keys and field.when[0] != field.id,
             f"{where}: {field.id} is shown by an option that does not exist")
    return ExtensionTool(**entry, extensions=tuple(accepts), requires=programs, minimum=low, maximum=high,
                         read_only=result == "text", extra=fields, text=source == "text", result=result)


def chain(data, where, owner, own, seen, name):
    """A list of steps. Each one gets what the step before it made."""
    only(data, where, "id", "title", "verb", "purpose", "icon", "steps")
    entry = common(data, where, owner, seen, name)
    written = data.get("steps")
    need(isinstance(written, list) and 1 <= len(written) <= MAX_STEPS, f"{where}.steps must hold 1 to {MAX_STEPS} steps")
    steps, specs = [], []
    for index, step in enumerate(written):
        at = f"{where}.steps[{index}]"
        only(step, at, "run", "options")
        name, options = step.get("run"), step.get("options", {})
        need(isinstance(name, str) and name, f"{at}.run must name an action")
        need(isinstance(options, dict), f"{at}.options must be an object")
        options = {key: str(value) if type(value) is int else value for key, value in options.items()}
        spec = own.get(f"{owner}/{name}") or (own.get(name) or TOOLS.get(name))
        if spec is None:
            # Another extension, which may be installed later. It is checked when the chain runs.
            need("/" in name and ID.fullmatch(name.partition("/")[0]), f"{at}.run: there is no action {name}")
        else:
            need(spec.gui and not getattr(spec, "steps", ()), f"{at}.run: {name} cannot be a step")
            need(not any(field.kind == "secret" and field.id in options for field in spec.fields),
                 f"{at}: a password cannot be stored in a step")
            try:
                validate_options(spec, options)
            except ValueError as error:
                raise ExtensionError(f"{at}: {error}") from None
        steps.append((spec.id if spec else name, options))
        specs.append(spec)
    for index, (before, after) in enumerate(zip(specs, specs[1:]), 1):
        need(not before or not after or before.output == ("text" if after.text else "files"),
             f"{where}.steps[{index}] cannot use what the step before it makes")
    first, last = specs[0], specs[-1]
    return ExtensionTool(**entry, steps=tuple(steps), extensions=first.extensions if first else (),
                         minimum=first.minimum if first else 1,
                         # An action for one file runs again for each file of a chain.
                         maximum=100 if not first or first.maximum == 1 else first.maximum,
                         text=bool(first and first.text), read_only=bool(last and last.output == "text"),
                         result=last.output if last else "files")


def programs(data):
    wanted = data.get("requires", [])
    need(isinstance(wanted, list) and len(wanted) <= 16, "requires must hold up to 16 programs")
    names = []
    for index, entry in enumerate(wanted):
        at = f"requires[{index}]"
        only(entry, at, "command", "package", "optional", "purpose")
        need(isinstance(entry.get("command"), str) and COMMAND.fullmatch(entry["command"]), f"{at}.command must be a program name")
        if not flag(entry, "optional", at):
            names.append(entry["command"])
    return tuple(names)


def parse(data):
    """The whole manifest. Keys outside `pentadTools` belong to Pentad, which checks them itself."""
    need(isinstance(data, dict), "manifest.json must hold an object")
    owner = data.get("id")
    need(isinstance(owner, str) and len(owner) <= 100 and ID.fullmatch(owner), "id must be lower-case words joined by . or -")
    need(owner != "pentad" and not owner.startswith("pentad."), "An id cannot start with pentad.")
    name = words(data.get("name"), "name", 40)
    version = data.get("version")
    need(isinstance(version, str) and len(version) <= 40 and re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+)?", version),
         "version must look like 1.0.0")
    need(data.get("apiVersion") == 1, "apiVersion must be 1")
    part = data.get("pentadTools")
    need(part is not None, "This extension has nothing for Pentad Tools")
    only(part, "pentadTools", "protocolVersion", "worker", "network", "graphics", "actions", "workflows")
    need(part.get("protocolVersion") == 1, "pentadTools.protocolVersion must be 1. A newer Pentad Tools may be needed")
    actions, chains = part.get("actions", []), part.get("workflows", [])
    need(isinstance(actions, list) and isinstance(chains, list) and 1 <= len(actions) + len(chains) <= 24,
         "pentadTools needs 1 to 24 actions and workflows")
    worker = part.get("worker", "")
    need(bool(worker) == bool(actions), "pentadTools.worker and actions belong together")
    if worker:
        need(isinstance(worker, str) and len(worker) <= 200 and WORKER.fullmatch(worker),
             "pentadTools.worker must be a file in the extension's folder")
    wanted, seen = programs(data), set()
    own = {}
    for index, entry in enumerate(actions):
        tool = action(entry, f"pentadTools.actions[{index}]", owner, wanted, seen, name)
        own[tool.id] = tool
    steps = [chain(entry, f"pentadTools.workflows[{index}]", owner, own, seen, name) for index, entry in enumerate(chains)]
    return Extension(owner, name, version, (*own.values(), *steps), worker, flag(part, "network", "pentadTools"),
                     flag(part, "graphics", "pentadTools"), wanted if worker else ())


def read(folder):
    try:
        with (folder / "manifest.json").open("rb") as file:
            raw = file.read(MAX_MANIFEST + 1)
        need(len(raw) <= MAX_MANIFEST, "manifest.json is too large")
        return json.loads(raw.decode("utf-8"))
    except OSError:
        raise ExtensionError("There is no manifest.json here") from None
    except (ValueError, RecursionError):
        raise ExtensionError("manifest.json is not valid JSON") from None
