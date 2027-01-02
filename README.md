# Pentad Tools

Local file operations in a normal desktop window or over a small, scriptable JSON interface. **No Pentad Shell, Quickshell, Hyprland, remote service or background daemon required.** This is an alpha extraction, not an already released replacement for all Pentad tools.

## Install from this checkout

Use a virtual environment on Linux (Python 3.10+):
```sh
python3 -m venv .venv
.venv/bin/python -m pip install '.[gui]'
.venv/bin/pentad-tools gui
```
For command line only, install `.` instead of `.[gui]` (no Python runtime dependencies). The desktop entry installed by the wheel calls `pentad-tools gui %F`; to integrate a venv with your desktop app menu, put its bin directory on the GUI session's PATH and install the included desktop file in `~/.local/share/applications/`. No distro store packages or Flatpak release are published here. A Qt platform plugin (xcb or Wayland) and matching OS libraries are needed on the target system.

## Tools

Choose files, drop them on the open panel, or search for a tool. Dropping on a tile selects a preset. Review the ordered inputs, action and options, then press the action button or **Ctrl+Enter**. Only this explicit step runs the helper. Small local raster previews can appear before you run anything. There is no global drop listener.

Drag files within the list or use **Alt+Up/Down** to reorder. **Delete** removes selected inputs from the list. **Escape** clears a search, returns to the catalog or requests cancellation of a running job. **Show in folder** asks the desktop to reveal the output directory. New files go beside the first input and never overwrite existing files. Checksum, OCR and PDF text extraction return text.

[Panel guide](docs/PANEL.md) covers the nine supported operations, desktop differences and keyboard controls.

| Operation | Additional local programs |
|---|---|
| Convert, resize, rotate/flip images | ImageMagick 7 (`magick`); codecs vary by build |
| Read text from image (OCR) | Tesseract and a language pack; uses the installed default |
| Merge PDF | `qpdf` |
| PDF to text | `qpdf`, Poppler's `pdftotext` |
| Video to GIF, extract an audio track | FFmpeg (`ffmpeg`), encoder support varies |
| File checksum | Python standard library |

`pentad-tools list` reports tools, options, selection limits and missing executables. Missing optional backends leave the rest of the app available. Availability is an executable probe, **not** a codec guarantee.

## Shell / standalone migration

The code for file operations was extracted unmodified from [maxxxbond/pentad at d919cbb](https://github.com/maxxxbond/pentad/tree/d919cbbad847f3a42c56f28c730b0ede15f529d0/tools). See [provenance](docs/PROVENANCE.md). The regular Qt window and command line share the same operation catalog and launch the same isolated runner. The existing sidebar view imports `qs.features.sidebar` and shell services; copying it would not make a standalone program. Our Qt Widgets host needs only Qt Essentials. No Pentad configuration is consulted by the nine public operations.

Only this standalone repository changes in this extraction. Until the shell points to a pinned standalone version, its old helper remains in the upstream repository. Do not fork feature development into both copies: next migrate the shell's caller to protocol v1, with parity checks and its current helper as a temporary compatibility fallback. Not all upstream operations are exposed yet; branded workflows, network translation and shell-dependent UI are outside this first cut.

### CLI
```sh
pentad-tools run --protocol 1 <<'JSON'
{"operation":"image.convert","inputs":["file:///absolute/path/picture.png"],"options":{"format":"webp"}}
JSON
```
See [protocol and lifecycle](docs/PROTOCOL.md). Tests: `python -m unittest discover -s tests -v` after installing the package. Run GUI tests headless with `QT_QPA_PLATFORM=offscreen`. [Validation scope](docs/VALIDATION.md).

[GPL-3.0-only](LICENSE). The original upstream [trademark policy](TRADEMARK.md) and complete [third-party license inventory](LICENSES/) are retained byte-for-byte. See [NOTICE](NOTICE) and [third-party scope](docs/third-party/README.md) for what is actually bundled here.
