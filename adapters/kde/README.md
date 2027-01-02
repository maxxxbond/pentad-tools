# Optional Plasma Wayland sidebar (review candidate)

Pentad Tools keeps one renderer, one list of operations, one set of theme assets,
and the v1 file runner. This adapter gives that same UI a different **native
surface role**, rather than showing an ordinary application window with a
left-ish screen position. The whole base app remains independently usable.

## Build and launch

This version targets an Arch-compatible KDE Plasma 6 Wayland installation with
system PySide6, Qt 6.12.1 and KDE LayerShellQt 6.8.4. The pinned Arch
2026-12-28 target uses QtWayland package **6.12.1-1**. No Hyprland dependency. Do
not install pip PySide6 in this native process; its bundled Qt is incompatible
with KWin's distro-built LayerShellQt. The wrapper runs `/usr/bin/python -I`.
The base `pentad-tools` wheel must itself be distributed as a native system
package without pip-bundled Qt; packaging that prerequisite is independent.
`PKGBUILD` is a local recipe, not an uploaded repository package. It pins the
exact reviewed native revisions; build/install in a staging environment, never
as a privileged action initiated from the GUI.

From the adapter source, configure with `cmake -S . -B build -DCMAKE_INSTALL_PREFIX=/usr`,
then `cmake --build build` and `DESTDIR=<staging-directory> cmake --install build`.
The adapter installs only two small native helpers, an ABI inventory, its launcher
and desktop entry. For a minimal guest proof without CMake, run
`./build-native.sh <build-directory>` with installed exact native development
packages; this writes the helpers and inventory but does not install anything. In Plasma assign a shortcut in System Settings to **Pentad Tools Sidebar**
or launch `pentad-tools-kde` (passive, no keyboard focus). For an explicit
keyboard shortcut that should focus the search immediately, use
`pentad-tools-kde --focus`. For unsupported platforms the CLI prints the
reason, then offers the explicit ordinary `pentad-tools gui` alternative; it
never quietly substitutes the latter. The explicit-open sidebar accepts files; the separate opt-in drag edge below can reveal itself on a real file offer. No global interception or arbitrary-edge reveal.

The native bridge uses KDE's public `LayerShellQt::Window::get` on only the
unmapped QWindow; top/left/bottom anchors, 8-logical-pixel margins, 390 logical
pixels width, top layer, zone zero (doesn't shrink maximized windows), keyboard
None for passive open, switching to on-demand only after an actual in-panel
left click or explicit `--focus` open; on deactivation it returns to None.
No permanent exclusive keyboard role. The compositor owns placement and dismissal.
An 8-pixel edge margin is intentional; the content uses existing opaque Pentad
surface roles, Geist, glyphs and UI, not the desktop accent/translucency.
Escape after deliberate activation and Close dismiss the sidebar and cancel an active job using the existing
runner lifecycle; QScreen removal closes it. Native picker is opened only by
explicit user choice. The ordinary GUI is untouched.

The independent registry probe is bounded to three seconds, checks layer-shell
protocol >= v4 (on-demand keyboard), and creates no surface. Because the public
KDE get() can return an object even if initialization failed, the bridge checks
that the Qt Wayland window's shell integration actually changed before allowing
show(). This one check uses an exact-version Qt private API (the same category
of Qt ABI dependency used by LayerShellQt itself). The build stamps the actual installed revision inventory of qt6-base, qt6-wayland,
layer-shell-qt, pyside6 and shiboken6. Launch checks those exact native package
revisions using read-only pacman metadata **before loading the native library**,
then verifies the inventory SHA256 embedded into the bridge, bridge API revision, and upstream Qt
version before passing pointers. Build metadata missing, any package upgrade
(including an unchanged upstream Qt version with a new distro pkgrel), or a
replaced/deleted Qt mapping fails closed; QGuiApplication membership, not arbitrary pointer dereference,
validates the QWindow argument. The package pins native revisions and must be
rebuilt/reviewed for Qt upgrades. We do not set a process-wide shell role, so
file chooser dialogs do not inherit the sidebar role. Unsupported fallback is
never silent. Fullscreen stacking is compositor-owned (top, not overlay). Focus transitions and explicit-open functionality were native-tested separately; mixed DPI/hotplug remain unverified.

Drag hover sees only MIME formats, not paths or content. Drop requests URIs only
after explicit release, validates all local files using existing Tools checks,
accepts only copy, preserves original data, and never starts an operation on its
own. A compatible visible target preselects the tool; an invalid/incompatible
selection falls back to choosing a tool. Jobs run asynchronously via the exact
same QProcess/runner with explicit Run and visible cancel/result.

## Optional persistent drag edge (individually native-tested, review candidate)

Launch **Pentad Tools Drag Edge** or `pentad-tools-kde --edge` to opt in to a
session-only passive 16-logical-pixel rail on the left. No autostart installed;
regular sidebar launcher remains explicit. The rail starts with no keyboard
focus or selected files. A real copy-capable file URI MIME offer revealing the
rail requests width 390 on the **same layer surface**. No URI payload is read
until deliberate release onto the compositor-configured full panel. Only then
are actual local files validated; an incompatible/remote offer is rejected.
Hover feedback uses the existing controls without moving them. Cancelled
hover returns to the narrow rail; early release during a pending resize,
unexpected width, missing configure within 1.5 seconds, native role failure,
or unavailable lock state disables the rail safely rather than reading or
showing an ordinary window. Click the rail to reveal it passively; click inside
the expanded panel to focus it. Hide (or Escape while focused) contracts the
same surface and disables keyboard; **Disable edge** destroys it. No daemon or
autostart mutation. A private runtime lock prevents duplicate rails per session.

The edge keeps the same left/top/bottom anchors, fixed left origin and
24-logical-pixel top/bottom margins in both widths (leaving hot corners free),
zone zero, top layer. It does not listen to global input and occupies only its
actual native surface; the intent is for KWin to stack it below a fullscreen
window. Read-only KScreenLocker `GetActive`, `ActiveChanged`, `AboutToLock`,
and service owner changes make lock/unknown state fail closed (reopen after
unlock). No inhibition or control of the lock screen. Native verification of exact commit `13097eb42e6e9a8e973c22d0ed70bf27c73b3bc0` on pinned Arch Plasma 6.8.4 / KWin 6.8.4-3 confirmed closed-rail Dolphin drag opening the same Wayland layer surface/offer, no keyboard entry or URI receive before actual drop, real conversion, lock exit/flock, locked launch rejection, explicit unlock relaunch and active conversion cancellation. The earlier parent native test covered hide, canceled drag and fullscreen; those particular interactions were not all repeated on the final lock fix. Do not advertise mixed DPI/hotplug or other distro parity. The exact upstream
[LayerShellQt 6.8.4 surface source](https://raw.githubusercontent.com/KDE/layer-shell-qt/v6.8.4/src/qwaylandlayersurface.cpp)
connects desired size updates to the existing native surface, and queues later
configure sizes through the Qt window. This supports the API approach but does
not substitute for actual compositor proof.

## Verification boundaries

The exact independent native proof used official signed Arch cached packages, a guest-compiled ABI-stamped bridge, real KWin layer-shell role and native Dolphin drop. 50/50 offscreen tests passed. Real source SHA stayed unchanged; WebP 800×480 was produced. Genuine full desktop screenshots and Wayland protocol logs were captured. The optional Qt imageformats plugin was absent, so completing WebP gave a generic preview icon. The combined source candidate itself still needs native acceptance; no general cross-distro or physical desktop compatibility claim. See [combined validation boundaries](../../docs/CROSS-DE.md).

References: [KDE LayerShellQt API](https://api.kde.org/legacy/plasma/layer-shell-qt/html/window_8h_source.html), [KDE initialization](https://api.kde.org/legacy/plasma/layer-shell-qt/html/window_8cpp_source.html), [Arch layer-shell-qt package and files](https://archlinux.org/packages/extra/x86_64/layer-shell-qt/), [Arch native PySide6](https://archlinux.org/packages/extra/x86_64/pyside6/).
