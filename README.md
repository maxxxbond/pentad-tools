<div align="center">

<h1>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/lockup.svg">
<img src="docs/assets/brand/lockup-on-light.svg" alt="Pentad Tools" height="72">
</picture>
</h1>

**Small file jobs, one small window.**

Merge PDFs, shrink a picture, read the text out of a photo, turn a clip into a GIF.<br>Everything runs on your computer, and your files stay where they are.

[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-869677)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-869677)](#install)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-869677)](#install)

![Read text from image: a photo of a receipt goes in, nine words come out](docs/assets/tools-text.png)

[What it does](#what-it-does) · [Install](#install) · [Use it in scripts](#use-it-in-scripts) · [The family](#the-pentad-family)

If Tools saves you an upload to a stranger's website, a ⭐ helps other people find it.

</div>

## What it does

Choose a tool, drop the files, press **Run**. The result appears next to the first file, and an existing file is never overwritten.

| Job | Needs |
| --- | --- |
| Convert, resize, rotate or flip pictures | ImageMagick 7 (`magick`) |
| Read text from a picture | Tesseract and a language pack |
| Merge PDFs | `qpdf` |
| Take the text out of a PDF | `qpdf` and Poppler (`pdftotext`) |
| Turn a video into a GIF, take the sound out of a video | FFmpeg |
| Work out a file's checksum | Nothing more |

A missing program only turns off the jobs that use it. `pentad-tools list` shows what is there and what is missing. Which picture and video formats work depends on how your distribution built ImageMagick and FFmpeg.

<p align="center"><img src="docs/assets/tools-merge.png" alt="Merge PDFs with three files in the list" width="720"></p>

Drag the files in the list to set the order before you merge PDFs. Nothing starts until you press Run, and Cancel stops the job. The window takes the colors of your desktop's Qt theme; the pictures here use a dark one.

It needs no Pentad, no Hyprland, no online service and nothing running in the background.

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
- **Tools**: Small jobs on files, in a window or from a script.
- [Download](https://github.com/maxxxbond/pentad-downloader): Saves what a link points at. An extension for Pentad.
- [Greeter](https://github.com/maxxxbond/pentad-greeter): A login screen for greetd. Experimental.
- [Core](https://github.com/maxxxbond/pentad-core): The contracts the apps share. For developers.

The marks are cut like the Pentad mark: straight cuts, clear gaps, light from the upper left. The palest stone in each one stands for your work.

Technology should give us time back, not take it. That is the idea behind Pentad, and each piece is held to it: it does its one job and gets out of the way.

## For developers

After installing, run `python -m unittest discover -s tests -v`; add `QT_QPA_PLATFORM=offscreen` to test the window without a display. [What was checked](docs/VALIDATION.md) · [How this relates to the tools inside Pentad](docs/MIGRATION.md) · [Where the code comes from](docs/PROVENANCE.md)

## License

[GPL-3.0-only](LICENSE). Bundled work: see [NOTICE](NOTICE) and [third-party scope](docs/third-party/README.md). The name Pentad: see [TRADEMARK.md](TRADEMARK.md).
