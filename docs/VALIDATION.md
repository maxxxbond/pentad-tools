# Validation
Run on each target before calling it supported. Offscreen tests verify real Qt handlers and helper processes, but do not validate native file pickers, a compositor session, portal permissions, distro packages or packaging for each target.

Release gates: install a clean wheel without Quickshell or Hyprland; show native Wayland and X11 windows; choose and drop files; run, cancel and confirm output paths, MIME types and collision handling; check missing dependencies. Test GNOME and Plasma Wayland, Hyprland, Niri and X11 on distro CI or hardware. Distribute native packages/Flatpak only after testing their actual backend availability and file selection/grants.

## Local evidence for this alpha (2026-12-25)

- Host: Debian 13.7 x86-64, Python 3.12.16 and PySide6 Essentials 6.12.1. No shell process or compositor configuration used. Verified a wheel installation into an isolated venv, not only imports from the checkout.
- 12 unittest cases: actual Qt button → helper → WebP result; two same-named inputs and keyboard reorder; explicit cancel on a real helper using a deliberately slow substitute image backend; graceful missing dependency; real checksums, image conversion/resizing/rotation, PDF merge order/text export, FFmpeg GIF/FLAC, Tesseract OCR; collision avoidance, protocol rejection and Unicode paths. The old source files remain byte-for-byte identical to their provenance checksums.
- Core interoperability tested independently: a v1 file-job payload made by pentad-core produced the same digest and filename through this CLI and Pentad's original worker.
- Rendering/interaction used Qt's offscreen platform, not a physical desktop. Xvfb could not establish a local listening socket; Weston 14 enabled its headless output but failed when creating its default display socket on this host. Neither proves interoperability on a live GNOME, Plasma, Hyprland or Niri session. OCR text quality varies with language packs; image/video format support depends on installed delegate/encoder builds.

## Panel acceptance on each desktop

Use a fresh user profile on a prepared test system. Record the exact Tools commit, wheel digest, distribution, desktop, Qt version, display backend, theme and scale. Use synthetic files only. Run the same installed `pentad-tools gui` entry in each case.

| Target | Native checks still required |
|---|---|
| Hyprland Wayland | File manager copy drop, fractional scaling between outputs, keyboard return after the picker |
| GNOME Wayland | Files drag, portal chooser grant and cancel, theme detection, keyboard and screen reader |
| Plasma Wayland | Dolphin drag, portal chooser, theme detection and fractional scale |
| Plasma X11 or another X11 desktop | xcb plugin, drag negotiation, focus traversal and title bar |
| Other Wayland compositors | Repeat each relevant check independently before claiming support |

At 360, 390 and 720 logical pixels, exercise both themes and scales 1, 1.25 and 2. Compare the content with the pinned Shell panel separately from window decorations. Try mixed remote/local input, a removed file, missing dependencies and a canceled picker. Confirm no job starts from selection alone. Verify reordered PDF text, unique output beside an existing file, cancellation cleanup, keyboard-only recovery and explicit folder opening. Headless results cannot establish those native integrations.
