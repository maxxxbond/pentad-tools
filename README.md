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

Select a tool, drop files or choose **Add files**, set an option and press **Run**. Reorder inputs by dragging them within the list before merging PDFs. Work only starts on Run. Escape or closing the chooser does not submit a job. Cancel stops the isolated helper; generated files are placed alongside the first selected input and existing files are not overwritten. Checksum only reads. Open output folder only opens a file-manager window on request. The input list holds up to 100 distinct existing local files (the largest supported batch); an overflowing drop or selection leaves the current list and result unchanged. Split larger selections into batches. Individual tools can have lower limits, which still apply on Run.

| Operation | Additional local programs |
|---|---|
| Convert, resize, rotate/flip, compress, remove metadata, images to PDF | ImageMagick 7 (`magick`); codecs and PDF policy vary by build |
| Read text from image (OCR) | Tesseract and a language pack; default or selected installed languages |
| Read QR codes or barcodes | ZBar (`zbarimg`); image format support may vary |
| Merge, split, extract/delete, unlock and rotate selected PDF pages | `qpdf` |
| Protect PDF with a password (AES-256) | `qpdf` 11.7 or newer |
| Compress PDF | `qpdf`, Ghostscript (`gs`) |
| Render PDF pages as PNG/JPEG (72/150/300 dpi) | `qpdf`, Poppler’s `pdftoppm` |
| PDF to text | `qpdf`, Poppler's `pdftotext` |
| Video to GIF, extract audio, compress, trim, fit for chat, vertical video | FFmpeg (`ffmpeg`/ `ffprobe`), encoder/filter support varies |
| Subtitles (SRT/WebVTT; optional video burn-in) | FFmpeg, `whisper-ctranslate2` supporting `--local_files_only`, pre-cached small model; libass for burn-in |
| Trim silence with word padding and optional matching subtitles | Same local transcription backend plus compatible `auto-editor` CLI |
| Create ZIP, extract ordinary ZIP/JAR or plain TAR | Python standard library |
| Create 7z or extract 7z, encrypted ZIP, uncommon ZIP codecs and supported RAR | 7-Zip CLI (`7z`); archive and RAR support depends on installed build |
| Create tar.zst | GNU tar and `zstd` |
| Extract compressed TAR | `gzip`, `bzip2`, `xz` or `zstd`, according to selected suffix |
| File checksum | Python standard library |

Typed options include custom resize/fit/fill, OCR language, selected PDF pages and resolution, GIF frame rate, expected checksum, video compression, trim and target size. Extract/delete pages and PDF password protection/unlock always create a new PDF; the original is retained. The password field is masked and cleared after dispatch. Protect requires confirmation in the GUI to avoid an accidental typo; unlock requires the correct password. The simple GUI offers 29 actions; image framing metadata, crop and OCR language discovery are CLI/client operations until a crop canvas is available.

`pentad-tools list` reports the package version, tools, options, selection limits and missing executables, probing each distinct executable once per response. Missing optional backends leave the rest of the app available. Availability is an executable probe, **not** a codec guarantee. Archives expose per-format and per-extension requirements, so ZIP and plain TAR do not need 7-Zip. Encryption or uncommon ZIP methods may need the optional native backend.

Archive extraction creates private regular files and directories only, never follows or restores archive links, permissions or special files, and rejects unsafe or conflicting paths. Limits per batch: 10,000 entries, 20,000 paths (including implicit directories), 1 GiB per file, 2 GiB expanded data, bounded metadata and a 15-minute extraction deadline. ZIP creation and ordinary ZIP extraction use the standard library with bounded reads; a native 7z member is streamed to a private file, rather than allowing an archiver to choose output paths. Encrypted archives require the correct password; the optional password is masked, cleared after dispatch, passed to 7z on stdin and not included in its argv. Very large, unusual or malformed archives can be refused, and native backend capabilities depend on the installed version. Originals are retained; extraction does not execute or recursively unpack discovered files.

Vertical video exports 1080 × 1920 with centered crop or whole-image blurred background, optional literal caption, and one mixed audio track. Captions need Fontconfig (fc-match) and an installed font covering the characters; missing coverage fails rather than silently drawing missing glyphs. The standalone caption is not the Shell's configurable game/logo/system marks; those remain a host integration gate. Transcription requires a trusted local `whisper-ctranslate2` installation with its small model already cached. Pentad does not download the model or send media to an online provider; it requests offline/local-cache mode, passes a neutral private mono PCM file, and excludes inherited remote credentials. Missing model or backend fails with an actionable message, without fallback. A subtitle batch shares one transcription process/model load. Silence trimming uses the installed auto-editor's loudness detection with padded spoken ranges; optional subtitles are transcribed from the edited copy. Local speech is limited to three hours per input/job deadline; private normalized audio and bounded transcript JSON are cleaned on completion or cancellation. Output files are private copies. Native codecs and model availability depend on the target machine.

## Create QR codes

Use **QR…** for styled SVG and PNG codes (including PNG 2×), or invoke the local versioned QR endpoint from another app. The same package owns structured barcode decoding. See [QR creation and protocol](docs/QR.md).

## Shell / standalone migration

The original code for file operations was extracted unmodified from [maxxxbond/pentad at d919cbb](https://github.com/maxxxbond/pentad/tree/d919cbbad847f3a42c56f28c730b0ede15f529d0/tools). See [provenance](docs/PROVENANCE.md). The regular Qt window and command line share the same operation catalog and launch the same isolated runner. The existing sidebar view imports `qs.features.sidebar` and shell services; copying it would not make a standalone program. Our Qt Widgets host needs only Qt Essentials. No Pentad configuration is consulted by the 32 public operations. Image and PDF compression return only smaller results; original files are kept.

Only this standalone repository changes in this extraction. The combined 0.1.0a2 review candidate covers both QR surfaces and the file catalog; it is not a published release. Until the shell points to a pinned standalone version, its old helper remains in the upstream repository. Do not fork feature development into both copies: migrate the host using the versioned FileSession interface or isolated protocol v1, with parity checks, explicit host-only exceptions and no automatic replay of started writes. Not all upstream operations are exposed yet; branded workflows, network translation and shell-dependent UI are outside this first cut.

### CLI
```sh
pentad-tools run --protocol 1 <<'JSON'
{"operation":"image.convert","inputs":["file:///absolute/path/picture.png"],"options":{"format":"webp"}}
JSON
```
See [protocol and lifecycle](docs/PROTOCOL.md), including the cancellable, namespaced host API. Tests: `python -m unittest discover -s tests -v` after installing the package. Run GUI tests headless with `QT_QPA_PLATFORM=offscreen`. [Validation scope](docs/VALIDATION.md).

[GPL-3.0-only](LICENSE). The original upstream [trademark policy](TRADEMARK.md) and complete [third-party license inventory](LICENSES/) are retained byte-for-byte. See [NOTICE](NOTICE) and [third-party scope](docs/third-party/README.md) for what is actually bundled here.
