# Tools cross-desktop candidate: one engine, two explicit native adapters

Status: review only. The common reviewed Tools base is `fec04428287919065f6e488a937c71abf3cf61cd`. The two native-tested individual branches are GNOME `504ac459297a89278a4acf3e8a80b487e9b8853c` and KDE `13097eb42e6e9a8e973c22d0ed70bf27c73b3bc0`. Their adapter files are preserved as-is in this integration; the command dispatcher and documentation are combined. Native proof of the separate candidates is not a native test of this combined package.

## Compatibility and install paths

- **Standalone**: `pentad-tools gui` or `pentad-tools list/run`; a virtualenv GUI may use PySide6 Essentials. Nothing starts in the background. The ordinary desktop entry remains the only base wheel desktop entry.
- **GNOME 51 Wayland**: explicit optional extension ZIP paired with the matching Tools build. The extension checks GNOME 51 Wayland and compositor ownership; the internal `gnome-panel` command requires the extension marker and private Wayland socket. No KDE CLI switches apply. Native role is a Mutter-owned DOCK, not a normal window. No GNOME extension is installed by the base wheel.
- **KDE Plasma Wayland**: explicit separate native package built for the exact recorded distro Qt/LayerShellQt ABI with distro-native PySide6. `pentad-tools-kde` invokes the KDE-only `kde-panel`, which fails closed on unsupported session, missing/mixed ABI or unexpected Qt backend. `--edge` opts into one passive rail; `--focus` explicitly activates the sidebar; they are mutually exclusive. No autostart or automatic bridge install. Do not use a pip GUI venv with this native bridge.

## Verified independent environments

| GNOME 51.2 / Mutter 51.2-2 (Arch) | KDE Plasma 6.8.4 / KWin 6.8.4-3 (Arch) |
|---|---|
| Real closed-edge Nautilus drag, 390×1408 owned dock, native keyboard/passive source focus, actual WebP and unchanged PNG, compact UI, Ctrl+Escape/overview/disable | Real closed-edge Dolphin drag with same layer surface, URI received after drop, native keyboard policy, actual WebP and unchanged PNG, lock/exit/flock, locked launch rejection, explicit relaunch, real active worker cancellation |

Both used exact signed cached Arch packages, disposable offline guests on the existing benchmark topology, unmodified native full-screen screenshots and a synthetic input whose unchanged SHA256 was `1f117c285b06c54c31b63b1f6f768d23273daf41a3fccc6627ff503b7f9784b6`. Output WebP 800×480 SHA256 `d89ec9d15f4d128964f6e7e97f7016cdf793ea72ce81f4f0c3bd172d80f27c1a` on both. No actual user host desktop installation. GNOME shell rail never requests payload; the actual Qt receiver can inspect its own delivered offer on drag-enter for action preview. KDE explicitly defers URI retrieval until release. Neither reads global drag or clipboard contents.

## Combined release gate

1. Review exact integration tree, source/wheel checksums, both opt-in installation docs and package boundaries. Confirm the base wheel has no native helper binary, extension installed data, extra native desktop launcher or autostart.
2. Run all combined CLI, Qt/engine, GNOME JS and KDE state/ABI tests. Prove commands do not cross-dispatch, incompatible flags are rejected, ordinary GUI remains unchanged and both adapter gates fail closed.
3. Native separate GNOME and KDE disposable guests must exercise the **combined** package, with each matching adapter's exact native packaging. Check real drag, conversion, focus/lock/cleanup and native role. A successful individual candidate is supporting evidence, not proof of the changed combined distribution. No universal cross-DE claim or implicit enable on package install.
4. Review mixed monitors/DPI/hotplug, unsupported versions/distro packaging, X11 behavior and accessibility separately. Fedora, other Linux distros and desktop environments are not verified. Do not publish/release or change user desktop without explicit approval.
