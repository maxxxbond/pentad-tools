# Source provenance

Source: maxxxbond/pentad, GPL-3.0-only, commit `d919cbbad847f3a42c56f28c730b0ede15f529d0`. Authors: maxxxbond and the Pentad contributors (see upstream Git history). Initial extraction byte-for-byte, with corresponding source SHA-256 values:

- `tools/pentad_file_tool.py` → `src/pentad_tools/engine/pentad_file_tool.py`: `c3d40cdffe4bb203ff8d5e5dd56d1530bfd05d6182729cf3e5eb7d80092964d7`
- `tools/pentad_tool_archive.py` → `src/pentad_tools/engine/pentad_tool_archive.py`: `17670274ae1b110eb47a3b4bbe4f60305d386c5a95ea9ed55a01479e3379ea05`
- `tools/pentad_tool_core.py` → `src/pentad_tools/engine/pentad_tool_core.py`: `d4ee64c8bacb198f5245f8bad2c14f1f485fd3644b91dc0f7c0e656444dd44bc`
- `tools/pentad_tool_image.py` → `src/pentad_tools/engine/pentad_tool_image.py`: `0301183e2260bd482e11e7ff04ad688db6e3dd7336b135fa94fdf648098d5386`
- `tools/pentad_tool_media.py` → `src/pentad_tools/engine/pentad_tool_media.py`: `647abb64314383fd2fea79375314f17495171d130b5a9577723ba12d119cd70d`
- `tools/pentad_tool_pdf.py` → `src/pentad_tools/engine/pentad_tool_pdf.py`: `1efb302604e1fcaa2673849bce8605ada0ceb5c36f5af8d794c2d2ea8cb27c12`

The bounded APNG resize guard merged in [Tools #1](https://github.com/maxxxbond/pentad-tools/pull/1) came from Pentad commit `7833a2ce9505d8f5b15ed827c0c9774f1a26703c` (GPL-3.0-only); it is retained in the synchronized image engine below.

The local registry now exposes 32 documented operations, of which 29 are available in the basic Qt form. Upstream files include other functions that are not public standalone entrypoints. New host, protocols, tests and packaging: GPL-3.0-only. This checkout does not bundle Qt, encoders or codecs.

The original `LICENSE`, `TRADEMARK.md`, and all eleven files under `LICENSES/` are retained byte-for-byte from the same commit, including notices for assets used elsewhere in Pentad. The [NOTICE](../NOTICE) and [third-party scope](third-party/README.md) distinguish this inherited inventory from the standalone wheel contents.

## Image geometry synchronization (2026-12-31)

From [Pentad `cd15008`](https://github.com/maxxxbond/pentad/tree/cd15008ec52ec58d0e1e8dfabb99ace8bf6fe921), GPL-3.0-only:

- `tools/pentad_tool_image.py` → `src/pentad_tools/engine/pentad_tool_image.py`: `4502028f80150efa1c3ea3d38c41138cd8b1705fd9bbea12bf54c8ad7bccf9a3` (source digest at synchronization, including the APNG refusal merged in #1; later namespaced imports and shared barcode decoding adapt this engine).
- `tools/pentad_tool_heif.py` → `src/pentad_tools/engine/pentad_tool_heif.py`: `58cd74b00c85200aac24118ee193da6ff8e7df492d54e554ec106950d51d8f6f` (exact current source).
- `pentad_file_tool.py`: adapted dispatch imports for `image.frame` and `image.crop`; other existing actions remain unchanged. No speech/provider/branding implementation imported.

No parallel resize/crop implementation is introduced. These files are synchronized as a migration step; Shell should eventually consume the reviewed and pinned Tools owner, not evolve its older copy. Original Shell geometry/HEIF/MPO test suites (17 cases) were verified against this synchronized engine.

## Shared barcode decoder (2026-12-31)

The new local barcode module builds on the QR parser concept in GPL-3.0-only [Pentad Capture `cd81654`](https://github.com/maxxxbond/pentad-capture/blob/cd81654f2913078cfd8ca7fa932484b1de0887f3/src/pentad_capture/qr.py), but preserves original bytes/CR, supports both QR and other types, bounds subprocess streams, and verifies ZBar Base64 metadata against raw output when required. `pentad_tool_image.py` delegates its previous raw scanner to this owner; `pentad_tool_core.py` adds optional output bounds to the existing supervised child runner. No new required dependency or unrelated engine changes.

## Local CLI discovery and launch (2026-12-31)

Reuse the isolated runner launch from [Tools #1](https://github.com/maxxxbond/pentad-tools/pull/1); the engine continues running with Python `-I`. For already validated ordinary UTF-8 POSIX URL paths, the standard-library percent decoder avoids importing the HTTP/TLS/proxy machinery; unusual encodings and platform-specific paths retain the standard-library URL-to-path conversion. No third-party code or dependency is added.

## PDF password operations

The existing local qpdf operation was exposed with explicit sensitive fields, a separate random owner password, private argument and output modes, version preflight, error redaction and a local-only GUI confirmation. The qpdf [CLI documentation](https://qpdf.readthedocs.io/en/stable/cli.html#encryption) describes the 11.7+ unambiguous flag syntax and AES-256; the [qpdf encryption implementation](https://github.com/qpdf/qpdf/blob/main/libqpdf/QPDF_encryption.cc) applies the 127-byte password bound. No cryptographic algorithm or third-party source is copied into Pentad.


## Portable video and local speech (2026-12-31)

Synchronize the speech operation from [Pentad `cd15008`](https://github.com/maxxxbond/pentad/tree/cd15008ec52ec58d0e1e8dfabb99ace8bf6fe921/tools) (GPL-3.0-only), retaining subtitle and padded-word silence-edit contracts. The standalone video owner no longer tries to import the unshipped Shell branding module; a portable literal caption is passed through a private text file to FFmpeg. Host branding remains a future adapter, not an implicit config read.
Whisper CLI [local cache option](https://github.com/Softcatala/whisper-ctranslate2/blob/main/src/whisper_ctranslate2/commandline.py), [auto-editor CLI](https://github.com/WyattBlue/auto-editor), and [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html) are used as installed optional programs, not bundled dependencies. The verified offline CLI contract and native editor fixture do not imply a live model accuracy result.

## Extensions (2027-01-02)

New code for this repository, GPL-3.0-only. It reads the manifest format of the Pentad shell (`manifest.json`, `settingsFields`, `requires`) and copies no shell code. Four more Material Symbols Rounded icons (extension, link, palette, tag; Apache-2.0) come from the Pentad repository. bubblewrap and git are used as installed programs, not bundled.
