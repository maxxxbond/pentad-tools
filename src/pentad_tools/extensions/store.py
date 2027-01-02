"""Where extensions live, which of them are on, and how one gets here."""

from contextlib import suppress
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time

from .manifest import Extension, ExtensionError, parse, read

MARKER = ".pentad-source.json"  # The same record Pentad keeps for its widgets.
MAX_FILE, MAX_TREE, MAX_FILES = 20 * 1024 * 1024, 50 * 1024 * 1024, 2000
CLONE_TIMEOUT = 120
HOSTS = ("github.com/", "gitlab.com/", "codeberg.org/")


def place(variable, fallback):
    base = os.environ.get(variable, "")
    return Path(base if os.path.isabs(base) else Path.home() / fallback)


def root():
    return place("XDG_DATA_HOME", ".local/share") / "pentad-tools" / "extensions"


def data_folder(extension):
    """What an extension may keep between runs, such as a downloaded model."""
    return place("XDG_DATA_HOME", ".local/share") / "pentad-tools" / "extension-data" / extension


def shell_root():
    """The plugins of the Pentad shell. Tools reads this folder and never writes to it."""
    return place("XDG_CONFIG_HOME", ".config") / "pentad" / "plugins"


def grants_path():
    return place("XDG_STATE_HOME", ".local/state") / "pentad-tools" / "extensions.json"


def grants():
    try:
        saved = json.loads(grants_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {key: value for key, value in saved.items() if isinstance(value, str)} if isinstance(saved, dict) else {}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        part.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def files_in(folder):
    """Every file of an extension. Links and special files could lead out of the folder."""
    total, found = 0, []
    for where, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name not in (".git", "__pycache__"))
        for name in folders + names:
            path = Path(where, name)
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ExtensionError(f"{path.relative_to(folder)} is a link or a special file, which is not allowed")
            if path == Path(folder, MARKER):
                continue
            total += info.st_size
            found.append(path)
            if info.st_size > MAX_FILE or total > MAX_TREE or len(found) > MAX_FILES:
                raise ExtensionError("The extension is too large")
    return sorted(found)


def digest(folder):
    result = hashlib.sha256()
    for path in files_in(folder):
        content = path.read_bytes()
        head = f"{path.relative_to(folder).as_posix()}\0{bool(path.stat().st_mode & 0o100)}\0{len(content)}\0"
        result.update(head.encode("utf-8", "surrogateescape") + content)
    return result.hexdigest()


def origin(folder):
    try:
        saved = json.loads((folder / MARKER).read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) and isinstance(saved.get("url"), str) else {}
    except (OSError, ValueError, RecursionError):
        return {}


@dataclass
class Installed:
    id: str
    folder: Path
    extension: Extension | None
    error: str = ""
    on: bool = False
    changed: bool = False
    own: bool = True

    @property
    def name(self):
        return self.extension.name if self.extension else self.id

    @property
    def url(self):
        return origin(self.folder).get("url", "")


def installed():
    """What is there now. Code is never run to find out."""
    found, allowed = {}, grants()
    for base, own in ((root(), True), (shell_root(), False)):
        try:
            folders = sorted(entry for entry in base.iterdir() if not entry.name.startswith(".") and entry.is_dir())
        except OSError:
            continue
        for folder in folders:
            if folder.name in found:
                continue
            try:
                data = read(folder)
                if not own and not (isinstance(data, dict) and "pentadTools" in data):
                    continue
                extension = parse(data)
                if extension.id != folder.name:
                    raise ExtensionError(f"Its folder must be named {extension.id}")
                same = allowed.get(extension.id) == digest(folder)
                found[folder.name] = Installed(extension.id, folder, extension, on=same, own=own,
                                               changed=not same and extension.id in allowed)
            except (ExtensionError, OSError) as error:
                if own:
                    found[folder.name] = Installed(folder.name, folder, None, str(error))
    return sorted(found.values(), key=lambda entry: entry.name.lower())


def get(extension):
    entry = next((entry for entry in installed() if entry.id == extension), None)
    if entry is None:
        raise ExtensionError(f"{extension} is not installed")
    return entry


def switch(extension, on):
    """Allow exactly the files that are there now. Any change needs a new yes."""
    entry, allowed = get(extension), grants()
    if on:
        if entry.extension is None:
            raise ExtensionError(entry.error)
        allowed[extension] = digest(entry.folder)
    else:
        allowed.pop(extension, None)
    write(grants_path(), allowed)


def copy(folder, target):
    """Copy an extension and check the copy, so what runs is what was allowed."""
    for path in files_in(folder):
        to = target / path.relative_to(folder)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, to, follow_symlinks=False)
        to.chmod(0o700 if path.stat().st_mode & 0o100 else 0o600)
    return digest(target)


def snapshot(extension, target):
    entry = get(extension)
    if not entry.on or copy(entry.folder, target) != grants().get(extension):
        raise ExtensionError(f"{entry.name} changed or was switched off. Look at it in Extensions first")
    return parse(read(target))


# --- Getting one ---------------------------------------------------------------

def git(*args, cwd=None):
    # Nothing of the person's own git setup may meet a stranger's repository, and no hook runs.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true", "SSH_ASKPASS": "true",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C"}
    command = ["git", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "core.symlinks=false",
               "-c", "core.hooksPath=/dev/null", *args]
    try:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
    except FileNotFoundError:
        raise ExtensionError("Installing from a link needs git") from None
    try:
        out, err = process.communicate(timeout=CLONE_TIMEOUT)
    except BaseException as error:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        if isinstance(error, subprocess.TimeoutExpired):
            raise ExtensionError("The download took too long") from None
        raise
    if process.returncode:
        reason = err.lower()
        if "not found" in reason or "authentication" in reason or "could not read username" in reason:
            raise ExtensionError("There is no public repository at this link")
        if "resolve host" in reason or "unable to access" in reason:
            raise ExtensionError("Could not reach the site. Check the connection")
        raise ExtensionError("Could not download this link")
    return out


@dataclass
class Found:
    """An extension that was downloaded and not installed yet."""

    extension: Extension
    folder: Path
    temporary: Path
    source: dict

    def discard(self):
        shutil.rmtree(self.temporary, ignore_errors=True)

    def notes(self):
        """What to know before saying yes."""
        lines = self.extension.access()
        present = next((entry for entry in installed() if entry.id == self.extension.id), None)
        if present and present.own:
            version = present.extension.version if present.extension else "the broken copy"
            lines.append(f"Replaces {version} that is installed now.")
            if present.url and present.url != self.source.get("url"):
                lines.append(f"The installed one came from another place: {present.url}")
        return lines


def fetch(source):
    """Download from an https link, or copy a folder of this computer. `#name` picks a folder inside."""
    text, _, inside = source.strip().partition("#")
    if text.startswith(HOSTS):
        text = "https://" + text
    local = text.startswith(("/", "~", "."))
    if not local and not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::\d+)?/[^\s@]+", text):
        raise ExtensionError("Paste a link that starts with https://, such as a GitHub page")
    if inside and (inside.startswith("/") or ".." in inside.split("/")):
        raise ExtensionError("The folder after # must be inside the repository")
    cache = place("XDG_CACHE_HOME", ".cache") / "pentad-tools"
    cache.mkdir(parents=True, exist_ok=True)
    for old in cache.glob("extension-*"):  # Left by a panel that closed during a download.
        with suppress(OSError):
            if time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
    temporary = Path(tempfile.mkdtemp(prefix="extension-", dir=cache))
    try:
        tree, commit, branch = temporary / "tree", "", ""
        if local:
            tree = Path(text).expanduser().absolute()
        else:
            # A page of a repository is a link people copy too.
            page = re.fullmatch(r"(https://github\.com/[^/]+/[^/]+?)(?:\.git|/)?(?:/tree/([A-Za-z0-9_][^/]*)(?:/(.+?))?/?)?", text)
            if page:
                text, branch, inside = page[1], page[2] or "", inside or page[3] or ""
            git("clone", "--quiet", "--depth", "1", "--no-tags", "--single-branch",
                *(["--branch", branch] if branch else []), "--", text, str(tree))
            commit = git("rev-parse", "HEAD", cwd=tree).strip()
            if any(line.startswith("120000 ") for line in git("ls-files", "--stage", cwd=tree).splitlines()):
                raise ExtensionError("The repository holds links, which are not allowed")
        folder = tree / inside if inside else tree
        if folder.is_symlink() or not folder.is_dir():
            raise ExtensionError("There is no such folder")
        if not inside and not (folder / "manifest.json").exists():
            several = sorted(path.parent.relative_to(tree).as_posix() for path in tree.glob("*/manifest.json"))
            if several:
                raise ExtensionError("There are several extensions here. Add one to the link: #" + ", #".join(several[:8]))
        extension = parse(read(folder))
        ready = temporary / "ready"
        copy(folder, ready)
        if extension.worker and not (ready / extension.worker).is_file():
            raise ExtensionError(f"The file {extension.worker} is missing")
        return Found(extension, ready, temporary, {"url": text, "ref": branch, "path": inside, "commit": commit})
    except BaseException as error:
        shutil.rmtree(temporary, ignore_errors=True)
        if isinstance(error, OSError):
            raise ExtensionError("Could not read the extension") from None
        raise


def install(found):
    """Put a reviewed extension in place and switch it on."""
    extension, base = found.extension, root()
    base.mkdir(parents=True, exist_ok=True)
    final, old = base / extension.id, base / f".{extension.id}.old"
    part = Path(tempfile.mkdtemp(prefix=".new-", dir=base))
    try:
        mark = copy(found.folder, part)
        write(part / MARKER, {**found.source, "installedAt": int(time.time())})
        shutil.rmtree(old, ignore_errors=True)
        if final.exists():
            final.rename(old)
        try:
            part.rename(final)
        except OSError:
            if old.exists():
                old.rename(final)
            raise
    finally:
        shutil.rmtree(part, ignore_errors=True)
        found.discard()
    shutil.rmtree(old, ignore_errors=True)
    write(grants_path(), {**grants(), extension.id: mark})
    return extension


def update(extension):
    """Fetch the newest version for review. None if it is already here."""
    entry = get(extension)
    source = origin(entry.folder)
    if not entry.own or not source:
        raise ExtensionError(f"{entry.name} was not installed from a link")
    found = fetch(source["url"] + (f"/tree/{source['ref']}" if source.get("ref") else "") + ("#" + source["path"] if source.get("path") else ""))
    if found.extension.id != extension:
        found.discard()
        raise ExtensionError("The link now holds another extension")
    if digest(found.folder) == digest(entry.folder):
        found.discard()
        return None
    return found


def remove(extension):
    entry = get(extension)
    if not entry.own:
        raise ExtensionError(f"{entry.name} belongs to Pentad. Remove it there, or switch it off here")
    shutil.rmtree(entry.folder)
    shutil.rmtree(data_folder(extension), ignore_errors=True)
    allowed = grants()
    allowed.pop(extension, None)
    write(grants_path(), allowed)


def workflow(name, steps):
    """The manifest for steps the person did by hand and wants again."""
    name = " ".join(name.split())
    taken = {entry.id for entry in installed()}
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-") or "workflow"
    if not slug[0].isalpha():
        slug = "my-" + slug
    key, number = "local." + slug, 2
    while key in taken:
        key, number = f"local.{slug}-{number}", number + 1
    return {"id": key, "name": name, "version": "1.0.0", "apiVersion": 1, "pentadTools": {
        "protocolVersion": 1,
        "workflows": [{"id": "run", "title": name, "purpose": f"Your workflow of {len(steps)} steps",
                       "steps": [{"run": operation, "options": options} for operation, options in steps]}]}}


def save_workflow(name, steps):
    data = workflow(name, steps)
    extension = parse(data)
    folder = root() / extension.id
    write(folder / "manifest.json", data)
    switch(extension.id, True)
    return extension
