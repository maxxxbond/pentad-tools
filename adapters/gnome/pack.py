#!/usr/bin/env python3
"""Build local native extension ZIP; never install/enable or overwrite a target."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

root = Path(__file__).resolve().parent / "pentad-tools@pentad.one"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path)
args = parser.parse_args()
if args.archive.exists():
    parser.error("archive exists; choose a fresh path")
if not args.archive.parent.is_dir():
    parser.error("archive parent does not exist")
with tempfile.TemporaryDirectory() as d:
    stage = Path(d) / "extension"
    shutil.copytree(root, stage, ignore=shutil.ignore_patterns("gschemas.compiled"))
    subprocess.run(["glib-compile-schemas", "--strict", str(stage / "schemas")], check=True)
    files = sorted(p for p in stage.rglob("*") if p.is_file())
    with zipfile.ZipFile(args.archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for f in files:
            info = zipfile.ZipInfo(f.relative_to(stage).as_posix(), date_time=(2026, 12, 30, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
print(args.archive)
