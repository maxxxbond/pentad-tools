<div align="center">

<h1>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/lockup.svg">
<img src="docs/assets/brand/lockup-on-light.svg" alt="Pentad Tools" height="72">
</picture>
</h1>

**Your file tools, in one panel.**

Merge PDFs, shrink a picture, read the text out of a photo, turn a clip into a GIF.<br>Add more with extensions, and save the steps as a workflow.

[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-869677)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-869677)](#install)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-869677)](#install)

![Pentad Tools at the left edge of the screen: the list of tools, and a clip turned into a GIF](docs/assets/tools.png)

[What it does](#what-it-does) · [Install](#install) · [Use it in scripts](#use-it-in-scripts) · [The family](#the-pentad-family)

If Tools saves you an upload to a stranger's website, a ⭐ helps other people find it.

</div>

## What it does

Drop the files, choose a tool, press the button. The result appears next to the first file, and an existing file is never overwritten.

| | Jobs | Needs |
| --- | --- | --- |
| **Pictures** | Convert, resize, rotate or flip, make smaller, remove the metadata, turn into a PDF | ImageMagick 7 (`magick`) |
| **Text and codes** | Read the text in a picture | Tesseract and a language pack |
| | Read a QR code or barcode | ZBar (`zbarimg`) |
| | Make a QR code | `qrencode` |
| **PDFs** | Merge, split, rotate, keep or remove pages, add or remove a password | `qpdf` (11.7 or newer to add a password) |
| | Make smaller | `qpdf` and Ghostscript |
| | Take out the text, turn pages into pictures | `qpdf` and Poppler |
| **Video and sound** | Make a GIF, compress, trim, fit to a file size, make vertical, take out the sound | FFmpeg |
| | Write subtitles, cut the silence | FFmpeg, `whisper-ctranslate2` with its small model already on your computer; `auto-editor` for silence |
| **Archives** | Pack and unpack ZIP | Nothing more |
| | Pack and unpack 7z, unpack RAR | 7-Zip (`7z`) |
| **Any file** | Work out the checksum and compare it | Nothing more |

A missing program only turns off the jobs that use it. `pentad-tools list` shows what is there and what is missing. [Every job in detail](docs/JOBS.md) has the options and limits.

Drag the files in the list to set the order before you merge PDFs. Nothing starts until you press the button, and Cancel stops the job.

### Extensions and workflows

Choose **Add extensions**, paste a link, and tools made by others join the list. [Download](https://github.com/maxxxbond/pentad-downloader) is one: it saves what a link points at. Send a result straight into the next tool, and keep the steps as a workflow that runs with one press.

An extension runs in a closed room: it reads only the files you give it, and uses the internet only if it asked and you agreed. This needs `bubblewrap`, and `git` to install from a link. [Use them and make your own](docs/EXTENSIONS.md)

<p align="center"><img src="docs/assets/tools-qr.png" alt="A link in the panel and its finished QR code in the Glacier style" width="720"></p>

**QR code** makes a code from a link or a text, in four ready styles or your own colors. Save it as PNG or SVG. [More about QR codes](docs/QR.md)

Tools slides out of the left edge of the screen, above your windows, and goes back when you are done. Give `pentad-tools gui` a key: it opens the panel and closes it.

```lua
-- Hyprland, hyprland.lua
hl.bind("SUPER + T", hl.dsp.exec_cmd("pentad-tools gui"))
```

```conf
# Sway
bindsym $mod+t exec pentad-tools gui
```

An ordinary window is in the settings, for those who like one better. [The panel](docs/PANEL.md)

It follows your desktop: light or dark, its accent color, its contrast. You can also fix the mode by hand. · [Appearance](docs/APPEARANCE.md)

The built-in tools work on your computer and send nothing anywhere. Tools needs no Pentad, no Hyprland and nothing running in the background.

## Install

This is an alpha, and there is no package yet. On Linux with Python 3.10 or newer:

```sh
git clone https://github.com/maxxxbond/pentad-tools
cd pentad-tools
python3 -m venv .venv
.venv/bin/python -m pip install '.[gui]'
.venv/bin/pentad-tools gui
```

For the command line alone, install `.` instead of `'.[gui]'`: it has no Python dependencies.

To have it in your app menu, put `.venv/bin` on the `PATH` of your session, then copy `share/applications/com.github.maxxxbond.PentadTools.desktop` to `~/.local/share/applications/` and the `share/icons` folder to `~/.local/share/`.

## Use it in scripts

```sh
pentad-tools run --protocol 1 <<'JSON'
{"operation":"image.convert","inputs":["file:///absolute/path/picture.png"],"options":{"format":"webp"}}
JSON
```

The answer is JSON too. See [the protocol](docs/PROTOCOL.md).

## The Pentad family

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/assets/family.png">
<img src="docs/assets/family-on-light.png" alt="The marks of the six pieces: Ring, Capture, Tools, Download, Greeter and Core" width="880">
</picture>
</p>

[Pentad](https://github.com/maxxxbond/pentad) is a desktop shell for Hyprland. These are the pieces of it that have a repository of their own. You take the one you need.

- [Ring](https://github.com/maxxxbond/pentad-ring): Your own actions in a round menu under the pointer.
- [Capture](https://github.com/maxxxbond/pentad-capture): A screenshot editor.
- **Tools**: Your file tools, in a side panel or from a script.
- [Download](https://github.com/maxxxbond/pentad-downloader): Saves what a link points at. An extension for Pentad and Tools.
- [Greeter](https://github.com/maxxxbond/pentad-greeter): A login screen for greetd. Experimental.
- [Core](https://github.com/maxxxbond/pentad-core): The contracts the apps share. For developers.

The marks are cut like the Pentad mark: straight cuts, clear gaps, light from the upper left. The palest stone in each one stands for your work.

Technology should give us time back, not take it. That is the idea behind Pentad, and each piece is held to it: it does its one job and gets out of the way.

## For developers

After installing, run `python -m unittest discover -s tests -v`; add `QT_QPA_PLATFORM=offscreen` to test the window without a display. [What was checked](docs/VALIDATION.md) · [How this relates to the tools inside Pentad](docs/MIGRATION.md) · [Where the code comes from](docs/PROVENANCE.md)

## License

[GPL-3.0-only](LICENSE). Bundled work: see [NOTICE](NOTICE) and [third-party scope](docs/third-party/README.md). The name Pentad: see [TRADEMARK.md](TRADEMARK.md).
