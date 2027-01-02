# Validation
Run on each target before calling it supported. Offscreen tests verify real Qt handlers and helper processes, but do not validate native file pickers, a compositor session, portal permissions, distro packages or packaging for each target.

Release gates: install a clean wheel without Quickshell or Hyprland; show native Wayland and X11 windows; choose and drop files; run, cancel and confirm output paths, MIME types and collision handling; check missing dependencies. Test GNOME and Plasma Wayland, Hyprland, Niri and X11 on distro CI or hardware. Distribute native packages/Flatpak only after testing their actual backend availability and file selection/grants.

## Local evidence for this alpha (2026-12-25)

- Host: Debian 13.7 x86-64, Python 3.12.16 and PySide6 Essentials 6.12.1. No shell process or compositor configuration used. Verified a wheel installation into an isolated venv, not only imports from the checkout.
- 12 unittest cases: actual Qt button → helper → WebP result; two same-named inputs and keyboard reorder; explicit cancel on a real helper using a deliberately slow substitute image backend; graceful missing dependency; real checksums, image conversion/resizing/rotation, PDF merge order/text export, FFmpeg GIF/FLAC, Tesseract OCR; collision avoidance, protocol rejection and Unicode paths. The old source files remain byte-for-byte identical to their provenance checksums.
- Core interoperability tested independently: a v1 file-job payload made by pentad-core produced the same digest and filename through this CLI and Pentad's original worker.
- Rendering/interaction used Qt's offscreen platform, not a physical desktop. Xvfb could not establish a local listening socket; Weston 14 enabled its headless output but failed when creating its default display socket on this host. Neither proves interoperability on a live GNOME, Plasma, Hyprland or Niri session. OCR text quality varies with language packs; image/video format support depends on installed delegate/encoder builds.

## Expanded local catalog (2026-12-31)

- 17 public operations, using the existing extracted engine and the same v1 runner. Eight newly exposed operations cover QR/barcode reading, image metadata removal/compression/PDF creation, PDF compression/splitting/whole-document rotation/150-dpi rendering.
- 21 real offscreen GUI/CLI contract tests passed in an isolated cloud fixture: PySide6 Essentials 6.8.2, ImageMagick 7.1.1-43, qpdf 12.2.0, Ghostscript 10.05.1, Poppler, qrencode 4.1.1 and ZBar 0.23.93. Verified read-only QR output, no input changes, explicit run/cancel, collision avoidance, PDF page count/rotation/resolution, default option validation and smaller-only compression. No live Wayland/X11 compositor test.
- A 300-switch isolated Qt fixture between existing image conversion and PDF merge measured 1,200 → 300 dependency probes after coalescing option refresh and reusing the dependency result. Median 36.746 → 14.633 ms; these are synthetic GUI method timings, not application startup or whole-desktop performance.
- A clean wheel was built and installed into a separate target; discovery returned 17 operations, and its real barcode CLI decoded all three styled QR fixtures without writing outputs.
- Optional converter availability depends on each distro's installed codecs/delegates and security policy. No runtime package or protocol change.

## Typed options and image geometry parity (2026-12-31)

- 25 CLI actions / 22 basic GUI actions. Three host-facing actions are frame metadata, stamp-checked crop, and OCR language discovery. All 23 overlapping Shell file actions accept their actual option/count contract; the 7 remaining unsupported actions are PDF lock/unlock, marked vertical video, subtitles/silence trimming and archive extraction/creation. Required fields in extract/delete/crop were tested with explicit values. No runtime fallback, permission or package change.
- 27 offscreen/CLI tests including real fit/fill/resize, source stamp and crop, refusal of APNG, partial PDF rotation/extraction/deletion, 72/150/300 dpi, OCR language, checksum verification, actual short video compression/trim/size/GIF, invalid options and working Qt forms. The 17 unchanged upstream image geometry, HEIF and MPO fixture tests also passed when run against the synchronized engine. Test environment as above; no live compositor verified.
- Clean installed wheel: discovery 25 CLI / 22 GUI, real frame/crop and language discovery. Eight offscreen form checks at 1/1.25/1.5/2 device-pixel ratios, 620×450 light and 335×320 dark; selected fit parameters and Run remained reachable. Existing two-tool 300-switch microbenchmark preserved 300 dependency probes; same-run median 12.925 ms for the 17-operation candidate vs 16.128 ms for typed fields, including new form validation. This is roughly 0.011 ms additional per switch, not end-to-end startup.

## Barcode decoder ownership

35/35 local tests passed, including actual ZBar + qrencode fixtures for Unicode, leading/trailing whitespace, multiple lines, CR/LF, CDATA delimiter, binary data and multi-code image, malformed XML/limits, exact counts, output bounds and recovery. Confirmed the signed-byte Base64 corruption in native ZBar 0.23.93 (upstream PR 311); the corrected shared decoder returns the raw exact bytes and never guesses positional association across mismatched records.
- Clean installed candidate decoded all six native synthetic text payloads exactly, including CR/LF, CJK and emoji. Separate installed CLI fixture medians (12 runs) were 116.204 ms plain XML and 128.051 ms for the Unicode/Base64 recovery case; distinct inputs, not an end-to-end startup comparison. The existing 17 upstream image geometry/HEIF/MPO tests also passed again.

## Cold discovery and isolated launcher

The installed prior and optimized wheels produced identical results on randomized paired synthetic fixtures (20 measured runs each, four warmups). Median list 39.004 → 33.031 ms, checksum 102.542 → 63.895 ms, and barcode 117.202 → 88.683 ms; the discovery probe count was 29 → 9. These are CLI timings, not whole-desktop startup. 38 standalone and 17 original geometry/HEIF/MPO tests passed. The Shell client uses the additive package version when present and retains compatibility with older protocol-1 owners.

## PDF password operations

- 27 public CLI actions / 24 basic GUI actions. 25 of the Shell's 30 file actions accept their actual option/count contract, including exact password whitespace; the remaining five are vertical video, subtitles, silence trimming and archive extraction/creation.
- 45/45 installed-wheel tests passed with native fixtures and offscreen Qt, including real AES-256 protect/unlock, Unicode/leading/trailing whitespace, wrong password, actual 127-byte boundary and rejection of 128 bytes, source/collision preservation, private output permissions, older qpdf rejection before creating the argument file, a separate random owner password, masked confirmation and clearing both fields on dispatch/failure, secret-bearing diagnostic redaction, and terminating a waiting qpdf stand-in without leftover arguments, partial output or running child.
- Eight actual offscreen form checks at 1×/1.25×/1.5×/2× device-pixel ratios and 620×450 light / 335×320 dark. Both secret fields and Run are reachable and stay within the window; a mismatched confirmation blocks Run. No real desktop, native file dialogs or distribution packages were tested. Temporary-file deletion is normal cleanup, not forensic erasure.

## Archive ownership and bounded extraction
- 29 public CLI actions / 26 basic GUI actions. ZIP creation and ordinary ZIP/JAR extraction and plain TAR require no executable. Per-choice and per-extension native dependencies are discovered once each. Other ZIP methods or encryption may require native 7z.
- On the isolated Linux fixture, 7-Zip 25.01, GNU tar and zstd were used for literal filename round trips (Unicode, leading dash, @, wildcard, duplicate basename and empty file). Other tests cover plain TAR/gzip/bzip2/xz, AES ZIP and encrypted 7z, wrong/missing password, source/collision preservation, private modes, cancellation and redaction, path traversal/absolute paths, symlinks, hardlinks, FIFO/device, duplicates/conflicts, metadata and byte/entry limits, and working offscreen Qt forms.
- Paired synthetic ZIP extraction (250 files x 4,096 bytes, three trials each, every output byte compared): bounded stdlib median 9.45 ms, native listing + one bounded stdout process per member 982.30 ms, legacy direct native extraction without those safeguards 7.09 ms. The two secure paths differ by about 104x for this fixture; the legacy direct path remains slightly faster. No general large-archive or 7z solid-archive speed claim. Per-member native extraction may be slower for large archives; compressed TAR may temporarily need space for its bounded uncompressed stream as well as output. Native codec support and live desktop behavior remain target-system gates.


## Portable media ownership
- 32 public CLI / 29 basic GUI actions. All 30 actual overlapping Shell action requests/options/counts validate; this is schema coverage, not host-specific behavior equivalence. Shell-branded marks and rich replay workflows remain integration gates.
- Real FFmpeg crop/blur 1080×1920, portrait top-band preservation, mixed dual audio, timed window, literal caption containing Unicode and filter-like characters (visually detected missing glyphs with default font, corrected with local Fontconfig coverage selection and rechecked actual Cyrillic frame), local demuxer rejection, actual burn-in with a synthetic transcription helper. Native auto-editor 31.14.0 performed a real cut of synthetic PCM with mocked spoken word timestamps; a stand-in also verifies cut-followed-by-subtitle timing and flags. No live Whisper model was installed, downloaded or invoked. Recording fake covers one model process for two inputs, exact local/cache arguments, sanitized environment, bounded invalid/empty results, redaction and SIGTERM child cleanup.
- Five paired native FFmpeg filter-only trials on a 1.2 s, 320×180, 8 fps synthetic clip: full-resolution blur median 312.08 ms, quarter-resolution blur median 130.33 ms (~2.39× faster). Sharp center sample byte-identical; mean absolute background RGB difference 1.17 / 0.85 / 1.32 of 255. This is filter work, not total encoding, UI latency, representative real-world footage or model speed.


## Combined owner review candidate
- Merge the two separately developed draft feature sets: expanded file/structured barcode catalog and styled QR renderer/editor. Preserve lazy CLI imports and add the QR verb/discovery fields to the same executable. Version 0.1.0a2 distinguishes the combined review candidate; no release was published.
- Package-relative engine imports and hostProtocol 1 with fresh FileSession request ownership. Tests inject fake same-named host modules and assert namespace isolation/no sys.path changes/no Qt import, text checksum, exact progress, cancellation before dispatch and during a synthetic writer, private cleanup and independent concurrent sessions.
- Combined install tests must include both QR PNG/SVG rendering and native decoding, standalone forms, actual Shell and Capture clients, all 30 Shell option/count contracts, and unavailable/old/partial capability gates. Packaging and live compositor verification remain separate.

## Window in Pentad's design (2027-01-02)
- The window and the QR editor are drawn with Pentad's tokens and cover all 29 GUI actions with their options. The catalog, protocol and CLI did not change.
- Offscreen tests: 135 ran with PySide6 6.12.1. Three fail in this container with and without this change: one TAR rejection test and two CLI import tests. Tests that need ImageMagick, which is absent there, were skipped.
- Merge, OCR, video to GIF, PDF passwords, ZIP both ways, barcode reading and QR export ran through the window with real programs. Light, dark and high contrast were looked at in 390 x 760 and 320 x 420 windows.
- Not checked: a native GNOME or KDE session with this window, a screen reader, and mixed display scales.

## Left panel (2027-01-02)
- `gui` opens a panel that slides out of the left edge; the ordinary window is a setting. The catalog, the protocol and the other commands did not change.
- Offscreen tests: 147 ran with PySide6 6.12.1. The same three fail as in the section above.
- Looked at in headless Sway with PySide6 6.12 and LayerShellQt 6.8.4: it opens above a tiled window without moving it, takes the keyboard, searches, goes back and closes with Escape, applies a theme, changes to the window and remembers it. A second launch adds files or closes the panel. The borderless window was looked at on X11 with Openbox.
- Not checked: Hyprland, KDE and GNOME sessions, files dragged onto the panel from another program, several displays.

## Extensions and workflows (2027-01-02)
- Actions of extensions run in bubblewrap 0.9 in the tests: no home folder, environment, network or write access to the inputs was reachable from inside, and cancelling leaves no process. Without bubblewrap the code does not run.
- [Download](https://github.com/maxxxbond/pentad-downloader) was installed with one manifest that the validator of the Pentad shell accepts too. With real yt-dlp it saved a video and the sound of a page on a local test server, and its two-step workflow ran FFmpeg on the result. Sites on the internet were not tried.
- The panel was looked at offscreen in light and dark: install, switch, use a result in the next tool, save a workflow.
- Not checked: extensions that use the graphics card, distributions that restrict user namespaces, and the panel with extensions in a live desktop session.
