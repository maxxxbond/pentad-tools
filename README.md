# Pentad Tools

Local file operations in a normal desktop window or over a small, scriptable JSON interface; optional native desktop panels are separate integrations. **No Pentad Shell, Quickshell, Hyprland, remote service or background daemon required.** This is an alpha extraction, not an already released replacement for all Pentad tools.

## Install from this checkout

Use a virtual environment on Linux (Python 3.10+):
```sh
python3 -m venv .venv
.venv/bin/python -m pip install '.[gui]'
.venv/bin/pentad-tools gui
```
For command line only, install `.` instead of `.[gui]` (no Python runtime dependencies). The desktop entry installed by the wheel calls `pentad-tools gui %F`; to integrate a venv with your desktop app menu, put its bin directory on the GUI session's PATH and install the included desktop file in `~/.local/share/applications/`. No distro store packages or Flatpak release are published here. A Qt platform plugin (xcb or Wayland) and matching OS libraries are needed on the target system.

## Tools

Choose files, drop them on the open panel, or search for a tool. Dropping on a tile selects a preset. Review the ordered inputs, action and options, then press the action button or **Ctrl+Enter**. Only this explicit step runs the helper. Small local raster previews can appear before you run anything. There is no global drop payload listener; optional adapters accept data only through their own native surfaces.

Drag files within the list or use **Alt+Up/Down** to reorder. **Delete** removes selected inputs from the list. **Escape** clears a search, returns to the catalog or requests cancellation of a running job. **Show in folder** asks the desktop to reveal the output directory. New files go beside the first input and never overwrite existing files. Checksum, OCR and PDF text extraction return text.

[Panel guide](docs/PANEL.md) covers the nine supported operations, desktop differences and keyboard controls. [Shared appearance/design code](docs/APPEARANCE.md) explains the System, Light, Dark and High contrast choices, native palette/accent adaptation and verified limits.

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

## Optional native desktop adapters (review candidate)

The standalone application and CLI remain the default. Native desktop integration is **opt-in**: choose only the adapter for your current Wayland desktop. Neither adapter is enabled, installed, or started by the base wheel. Both use the same Tools catalog, artwork, GUI renderer and v1 runner; neither silently replaces the native panel with a normal window when unavailable.

| Desktop | Optional integration | Individual native verification |
|---|---|---|
| GNOME Shell 51 / Wayland | [GNOME extension](docs/GNOME.md), matching Tools wheel; explicit extension install and enable | Arch, GNOME 51.2 / Mutter 51.2-2: closed-edge Nautilus drag, copy and WebP, keyboard focus, compact result, hide and disable |
| KDE Plasma 6 / Wayland | [KWin LayerShellQt adapter](adapters/kde/README.md), system-native Tools and PySide6; separately built ABI-pinned adapter package | Arch, Plasma 6.8.4 / KWin 6.8.4-3: closed-edge Dolphin drag, same layer surface, WebP, passive focus, lock/disable and active-job cancellation |

- GNOME: build the matching extension archive with `python adapters/gnome/pack.py <output.zip>`, then voluntarily install/enable it using GNOME Extensions on the supported session. The matching GUI Tools launcher must be available to GNOME Shell. The extension's rail and keyboard shortcut are separate from regular app launch.
- KDE: the distro-native Qt/PySide6 package is required; don't mix a pip-bundled Qt process with KWin's native bridge. Build the separately pinned package in a compatible staging environment, install it explicitly, then choose the **Pentad Tools Sidebar** or optional **Pentad Tools Drag Edge** launcher. No autostart is installed. `--focus` and `--edge` are distinct KDE-only modes.
- On unsupported desktops, keep using `pentad-tools gui` or `pentad-tools list/run` explicitly. There is no universal native adapter, automatic desktop modification, or Fedora packaging claim.

For system appearance role mappings, optional GNOME Gtk/libadwaita colors and fallbacks, see [platform semantic colors](docs/NATIVE-APPEARANCE.md).

The individual native adapter commits were tested in separate disposable Arch guests. The combined source candidate must receive its own native acceptance run before a combined release. Other versions, distributions, X11, mixed scaling and physical multi-monitor hardware remain unverified. See [integration validation boundaries](docs/CROSS-DE.md) and each adapter's documentation.
