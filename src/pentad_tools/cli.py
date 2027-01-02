"""Shell-neutral launch and discovery. Import Qt only for a GUI user."""

import os
import sys
from . import __version__


def runner_argv(protocol=None):
    # The explicit CLI protocol is validated by the isolated runner. Defer the
    # registry import to discovery or callers asking for the default version.
    if protocol is None:
        from .catalog import PROTOCOL

        protocol = PROTOCOL
    return [
        sys.executable,
        "-I",
        os.path.join(os.path.dirname(__file__), "runner.py"),
        "--protocol",
        str(protocol),
    ]


def qr_argv():
    return [sys.executable, "-I", os.path.join(os.path.dirname(__file__), "engine", "pentad_qr.py"),
            "--protocol", "1"]


def extension_command(args):
    """Look after extensions without a window. Returns the exit code."""
    from .extensions import store
    from .extensions.manifest import ExtensionError

    def review(found):
        """Show what it may do and ask. Installing is the yes."""
        extension = found.extension
        print(f"{extension.name} {extension.version} ({extension.id})")
        for tool in extension.tools:
            print("  " + tool.label)
        for line in found.notes():
            print("- " + line)
        if not args.yes and input("Install it? [y/N] ").strip().lower() not in ("y", "yes"):
            found.discard()
            print("Not installed.")
            return 1
        store.install(found)
        print("Installed and switched on.")
        return 0

    if args.action in ("install", "check") and os.path.isdir(args.name):
        args.name = os.path.abspath(args.name)
    try:
        if args.action == "list":
            for entry in store.installed():
                state = (entry.error or ("on" if entry.on else
                         "off, changed since you allowed it" if entry.changed else "off"))
                print(f"{entry.id}\t{entry.extension.version if entry.extension else '-'}\t{state}")
            return 0
        if args.action == "check":
            found = store.fetch(args.name)
            found.discard()
            print(f"{found.extension.name} {found.extension.version} is ready to install.")
            return 0
        if args.action == "install":
            return review(store.fetch(args.name))
        if args.action == "update":
            found = store.update(args.name)
            if found is None:
                print("Already up to date.")
                return 0
            return review(found)
        if args.action == "remove":
            store.remove(args.name)
        else:
            store.switch(args.name, args.action == "on")
        print("Done.")
        return 0
    except (ExtensionError, OSError, EOFError) as error:
        print(str(error) or "Not installed.", file=sys.stderr)
        return 1


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        prog="pentad-tools", description="Local file tools for Linux"
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    ui = sub.add_parser("gui", help="Open the desktop application")
    place = ui.add_mutually_exclusive_group()
    place.add_argument("--panel", dest="place", action="store_const", const="panel",
                       help="Slide out of the left edge, whatever the setting says")
    place.add_argument("--window", dest="place", action="store_const", const="window",
                       help="Open an ordinary window, whatever the setting says")
    ui.add_argument("files", nargs="*")
    sub.add_parser(
        "list", help="Print the v1 operations and runtime availability as JSON"
    )
    job = sub.add_parser("run", help="Read one file.run payload from stdin")
    job.add_argument("--protocol", type=int, required=True)
    job.add_argument("--progress", action="store_true", help="Report extension progress on standard error")
    qr = sub.add_parser("qr", help="Render or save a local QR code from stdin")
    qr.add_argument("--protocol", type=int, required=True)
    others = sub.add_parser("extension", help="Install and look after tools made by others")
    act = others.add_subparsers(dest="action", required=True)
    for name, text, about in (
            ("list", "Show what is installed", ""),
            ("install", "Install from a link or a folder", "link or folder"),
            ("update", "Get the newest version", "extension id"),
            ("remove", "Remove it and what it stored", "extension id"),
            ("on", "Allow the files that are there now", "extension id"),
            ("off", "Stop using it, and keep it", "extension id"),
            ("check", "For authors: check a folder or a link", "link or folder")):
        one = act.add_parser(name, help=text)
        if about:
            one.add_argument("name", help=about)
        if name in ("install", "update"):
            one.add_argument("--yes", action="store_true", help="Install without asking")
    args = parser.parse_args(argv)
    if args.command == "extension":
        return extension_command(args)
    if args.command == "list":
        import json
        from . import extensions
        from .catalog import discovery

        extensions.refresh()
        print(json.dumps(discovery()))
        return 0
    if args.command == "qr":
        from .engine.pentad_qr import main as qr_main

        return qr_main(["--protocol", str(args.protocol)])
    if args.command == "run":
        cmd = runner_argv(args.protocol) + (["--progress"] if args.progress else [])
        os.execv(cmd[0], cmd)
    place = getattr(args, "place", None)
    files = getattr(args, "files", [])
    from . import instance, settings

    asked = os.environ.get("QT_QPA_PLATFORM")

    if (place or settings.load()["open"]) == "panel" and instance.send(files):
        return 0
    try:
        from .gui import launch
    except ModuleNotFoundError as e:
        if e.name != "PySide6":
            raise
        print(
            "Desktop UI requires PySide6 (install pentad-tools[gui]). The CLI works without Qt.",
            file=sys.stderr,
        )
        return 2
    done = launch(files, place)
    if isinstance(done, int):
        return done
    # A surface cannot change its role, and Qt not its platform: start afresh.
    place, files = done
    if os.environ.get("QT_QPA_PLATFORM") != asked:
        os.environ.pop("QT_QPA_PLATFORM", None) if asked is None else os.environ.update(QT_QPA_PLATFORM=asked)
    os.execv(sys.executable, [sys.executable, *(["-P"] if sys.version_info >= (3, 11) else []),
                              "-m", "pentad_tools", "gui", "--" + place, "--", *files])
