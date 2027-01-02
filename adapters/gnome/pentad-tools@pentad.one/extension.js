/* Native, opt-in GNOME 51 Wayland host for the shared Pentad Tools UI.
 * Only a compositor-owned WaylandClient can be turned into our dock.
 * No global drag data, clipboard read, input injection, title or PID matching. */
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Config from 'resource:///org/gnome/shell/misc/config.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import {area, rail, compatible, control, eligibleOwnedWindow, focusAllowed} from './model.mjs';

const removeSource = source => { if (source) GLib.Source.remove(source); };
function stopOwned(proc) {
    // Cleanup has no UI/object references and ends on the owned child's exit.
    // The host handles TERM by cancelling its one-shot runner; runner parent-death
    // protection covers the bounded forced exit if the GUI is wedged.
    try { proc.send_signal(15); } catch (_) { return; }
    let grace = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 8000, () => {
        grace = 0;
        try { proc.force_exit(); } catch (_) { /* already stopped */ }
        return GLib.SOURCE_REMOVE;
    });
    proc.wait_async(null, (p, result) => {
        try { p.wait_finish(result); } catch (_) { /* child already gone */ }
        removeSource(grace);
        grace = 0;
    });
}

export default class PentadToolsExtension extends Extension {
    enable() {
        if (!compatible(Config.PACKAGE_VERSION, GLib.getenv('XDG_SESSION_TYPE'),
                        Meta.WaylandClient?.new_subprocess)) {
            console.warn('Pentad Tools: this native adapter requires GNOME 51 Wayland.');
            return;
        }
        this._enabled = true;
        this._settings = this.getSettings();
        this._signals = [];
        this._rails = [];
        this._window = null;
        this._windowSignal = 0;
        this._owner = null;
        this._proc = null;
        this._io = null;
        this._monitor = global.display.get_primary_monitor();
        this._desiredOpen = false;
        this._focus = false;
        this._pendingFocus = false;
        this._focusUntil = 0;
        this._focusTimer = 0;
        this._inhibited = false;
        this._hoverTimer = 0;
        this._startTimer = 0;
        this._geometryTimer = 0;
        this._connect(global.display, 'window-created', (_display, win) => this._consider(win));
        this._connect(global.window_manager, 'map', (_wm, actor) => {
            const win = actor.meta_window;
            this._consider(win);
            if (win === this._window && this._desiredOpen) {
                this._schedulePosition();
                this._queueFocus();
            }
        });
        this._connect(Main.layoutManager, 'monitors-changed', () => this._monitorsChanged());
        this._connect(global.display, 'in-fullscreen-changed', () => this._environmentChanged());
        this._connect(Main.sessionMode, 'updated', () => this._environmentChanged());
        this._connect(Main.overview, 'showing', () => { this._hide(); this._refreshRails(); });
        this._connect(Main.overview, 'hidden', () => this._refreshRails());
        Main.wm.addKeybinding('toggle-tools', this._settings, Meta.KeyBindingFlags.NONE,
            Shell.ActionMode.NORMAL, () => this._toggle(global.display.get_current_monitor(), true));
        this._makeRails();
    }

    _connect(obj, signal, fn) { this._signals.push([obj, obj.connect(signal, fn)]); }
    _work(index) {
        if (index < 0 || index >= Main.layoutManager.monitors.length)
            return null;
        return global.workspace_manager.get_active_workspace().get_work_area_for_monitor(index);
    }
    _available(index) {
        return this._enabled && !Main.sessionMode.isLocked && !Main.overview.visible &&
            !!area(this._work(index)) && !global.display.get_monitor_in_fullscreen(index);
    }
    _environmentChanged() {
        if (!this._available(this._monitor)) this._hide();
        this._refreshRails();
    }
    _monitorsChanged() {
        this._monitor = global.display.get_primary_monitor();
        if (!this._available(this._monitor)) this._hide();
        this._makeRails();
        this._schedulePosition();
    }
    _clearRails() {
        removeSource(this._hoverTimer); this._hoverTimer = 0;
        for (const actor of this._rails) {
            actor._delegate = null;
            Main.layoutManager.removeChrome(actor);
            actor.destroy();
        }
        this._rails = [];
    }
    _makeRails() {
        this._clearRails();
        Main.layoutManager.monitors.forEach((_monitor, index) => {
            const actor = new St.Button({style_class: 'pentad-tools-rail', reactive: true,
                can_focus: true, track_hover: true, accessible_name: 'Toggle Pentad Tools'});
            actor.connect('clicked', () => this._toggle(index, true));
            actor.connect('enter-event', () => {
                if (!this._desiredOpen && this._settings.get_boolean('hover-to-open')) {
                    removeSource(this._hoverTimer);
                    this._hoverTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 260, () => {
                        this._hoverTimer = 0;
                        if (this._available(index) && actor.hover) this._open(index, false);
                        return GLib.SOURCE_REMOVE;
                    });
                }
                return Clutter.EVENT_PROPAGATE;
            });
            actor.connect('leave-event', () => {
                removeSource(this._hoverTimer); this._hoverTimer = 0;
                return Clutter.EVENT_PROPAGATE;
            });
            // Optional edge reveal when the shell receives external drag motion.
            // The actor is never a drop recipient and never asks for any MIME data.
            // Only a real Wayland offer to our dedicated Qt surface can be accepted.
            actor._delegate = { handleDragOver: source => {
                if (source === Main.xdndHandler && !this._desiredOpen && this._available(index))
                    this._open(index, false);
                return DND.DragMotionResult.CONTINUE;
            }};
            Main.layoutManager.addChrome(actor, {affectsStruts: false, trackFullscreen: true});
            this._rails.push(actor);
        });
        this._refreshRails();
    }
    _refreshRails() {
        this._rails.forEach((actor, index) => {
            const bounds = rail(this._work(index), this._desiredOpen && this._monitor === index);
            if (!bounds || !this._available(index)) { actor.hide(); return; }
            actor.set_position(bounds.x, bounds.y);
            actor.set_size(bounds.width, bounds.height);
            actor.show();
        });
    }
    _toggle(index, focus) {
        if (this._desiredOpen && index === this._monitor) this._hide();
        else this._open(index, focus);
    }
    _open(index, focus) {
        if (!this._available(index)) return;
        this._monitor = index;
        this._desiredOpen = true;
        this._focus = focus;
        this._pendingFocus = focus;
        this._focusUntil = focus ? GLib.get_monotonic_time() + 2500000 : 0;
        if (!this._proc) this._launch();
        else if (this._window) this._show();
        this._refreshRails();
    }
    _binary() {
        const local = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'pentad-tools']);
        const installed = GLib.find_program_in_path('pentad-tools');
        for (const p of [installed, local]) {
            if (p && GLib.path_is_absolute(p) && GLib.file_test(p, GLib.FileTest.IS_REGULAR) &&
                    GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE)) return p;
        }
        return null;
    }
    _launch() {
        const binary = this._binary();
        if (!binary) { this._failure('Install Pentad Tools with its GUI dependencies.'); return; }
        const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.STDOUT_PIPE |
            Gio.SubprocessFlags.STDERR_SILENCE});
        launcher.setenv('QT_QPA_PLATFORM', 'wayland', true);
        launcher.setenv('PENTAD_GNOME_ADAPTER', '1', true);
        const initial = area(this._work(this._monitor));
        if (!initial) { launcher.close(); this._failure('No panel workarea.'); return; }
        launcher.setenv('PENTAD_GNOME_PANEL_SIZE', `${initial.width}x${initial.height}`, true);
        try {
            this._owner = Meta.WaylandClient.new_subprocess(global.context, launcher, [binary, 'gnome-panel']);
            const proc = this._owner.get_subprocess();
            if (!proc) throw new Error('No owned client process');
            this._proc = proc;
            this._io = new Gio.Cancellable();
            this._readControl(proc, '', this._io);
            proc.wait_async(null, (p, result) => {
                try { p.wait_finish(result); } catch (_) { /* already stopped */ }
                if (this._proc !== p) return;
                this._resetClient();
                if (this._enabled) this._refreshRails();
            });
            this._startTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 8000, () => {
                this._startTimer = 0;
                if (this._proc === proc && !this._window)
                    this._failure('No native owned panel appeared.');
                return GLib.SOURCE_REMOVE;
            });
        } catch (e) {
            console.warn(`Pentad Tools: native launch failed: ${e.message}`);
            this._failure('Native panel could not start.');
        } finally { launcher.close(); }
    }
    _readControl(proc, rest, token) {
        if (this._proc !== proc || token.is_cancelled()) return;
        const stream = proc.get_stdout_pipe();
        stream.read_bytes_async(128, GLib.PRIORITY_DEFAULT, token, (s, r) => {
            if (this._proc !== proc || token.is_cancelled()) return;
            try {
                const bytes = s.read_bytes_finish(r).get_data();
                if (!bytes.length) return;
                const parsed = control(rest, String.fromCharCode(...bytes));
                for (const message of parsed.messages) {
                    if (message === 'HIDE') this._hide();
                    else if (message === 'FOCUS') this._requestFocus(true);
                }
                this._readControl(proc, parsed.rest, token);
            } catch (_) { if (!token.is_cancelled()) this._failure('Invalid panel status channel.'); }
        });
    }
    _consider(win) {
        if (!this._enabled || !this._owner || this._window || !win ||
            win.get_client_type() !== Meta.WindowClientType.WAYLAND) return;
        // Never attach to a matching title, app-id or spoofable client PID.
        try {
            if (!eligibleOwnedWindow(this._owner, win, Meta.WindowClientType.WAYLAND, Meta.WindowType.NORMAL)) return;
            this._window = win;
            this._windowSignal = win.connect('unmanaged', () => {
                if (this._window !== win) return;
                removeSource(this._geometryTimer); this._geometryTimer = 0;
                this._clearFocus();
                this._window = null; this._windowSignal = 0; this._inhibited = false;
                this._desiredOpen = false; this._refreshRails();
            });
            removeSource(this._startTimer); this._startTimer = 0;
            win.set_type(Meta.WindowType.DOCK);
            win.hide_from_window_list();
            win.stick();
            win.make_above();
            if (this._desiredOpen && this._available(this._monitor)) this._show();
            else this._hide();
        } catch (e) {
            console.warn(`Pentad Tools: could not configure owned panel: ${e.message}`);
            this._failure('Compositor refused native panel configuration.');
        }
    }
    _position() {
        const win = this._window;
        const rect = area(this._work(this._monitor));
        if (!win || !rect || !this._owner?.owns_window(win)) return;
        win.move_to_monitor(this._monitor);
        win.move_resize_frame(false, rect.x, rect.y, rect.width, rect.height);
    }
    _schedulePosition() {
        removeSource(this._geometryTimer); this._geometryTimer = 0;
        const win = this._window;
        if (!win || !this._desiredOpen || !this._owner?.owns_window(win)) return;
        let attempts = 0;
        this._geometryTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
            if (this._window !== win || !this._desiredOpen || !this._owner?.owns_window(win) ||
                    !this._available(this._monitor)) {
                this._geometryTimer = 0; return GLib.SOURCE_REMOVE;
            }
            const target = area(this._work(this._monitor));
            const actual = win.get_frame_rect();
            if (actual.x === target.x && actual.y === target.y &&
                    actual.width === target.width && actual.height === target.height) {
                this._geometryTimer = 0; return GLib.SOURCE_REMOVE;
            }
            if (attempts++ >= 5) {
                this._geometryTimer = 0;
                this._failure('The compositor did not accept the requested panel geometry.');
                return GLib.SOURCE_REMOVE;
            }
            try { this._position(); }
            catch (e) {
                this._geometryTimer = 0; this._failure(`Could not position native panel: ${e.message}`);
                return GLib.SOURCE_REMOVE;
            }
            return GLib.SOURCE_CONTINUE;
        });
    }
    _clearFocus() {
        removeSource(this._focusTimer); this._focusTimer = 0;
        this._pendingFocus = false;
        this._focusUntil = 0;
    }
    _requestFocus(pointerRequired) {
        const win = this._window;
        if (!pointerRequired && GLib.get_monotonic_time() > this._focusUntil) this._clearFocus();
        if (!focusAllowed(this._owner, win, Meta.WindowType.DOCK,
                this._desiredOpen && !this._inhibited && this._available(this._monitor),
                pointerRequired || this._pendingFocus, pointerRequired)) return false;
        this._clearFocus();
        // DOCK ignores implicit clicks; Mutter supports explicit focus after map.
        try { win.focus(global.get_current_time()); return true; }
        catch (e) { console.warn(`Pentad Tools: owned panel focus failed: ${e.message}`); return false; }
    }
    _queueFocus() {
        if (!this._pendingFocus || this._focusTimer) return;
        this._focusTimer = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._focusTimer = 0;
            this._requestFocus(false);
            return GLib.SOURCE_REMOVE;
        });
    }
    _show() {
        const win = this._window;
        if (!win || !this._available(this._monitor)) { this._hide(); return; }
        try {
            this._position();
            if (this._inhibited) { win.uninhibit_mapped(); this._inhibited = false; }
            this._schedulePosition();
            const actor = win.get_compositor_private();
            // On a drag reveal, map immediately. Explicit activation is a short
            // compositor-native slide; no fake cursor/UI and no forced focus on hover.
            if (this._focus) {
                if (actor) {
                    actor.remove_all_transitions();
                    actor.translation_x = -area(this._work(this._monitor)).width;
                    actor.ease({translation_x: 0, duration: 160, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
                }
                this._focus = false;
                this._queueFocus();
            }
            this._refreshRails();
        } catch (e) { this._failure(`Could not show native panel: ${e.message}`); }
    }
    _hide() {
        this._desiredOpen = false; this._focus = false;
        this._clearFocus();
        removeSource(this._geometryTimer); this._geometryTimer = 0;
        if (this._window && !this._inhibited) {
            try {
                const actor = this._window.get_compositor_private();
                if (actor) { actor.remove_all_transitions(); actor.translation_x = 0; }
                this._window.inhibit_mapped(); this._inhibited = true;
            } catch (e) { console.warn(`Pentad Tools: could not hide panel: ${e.message}`); }
        }
        this._refreshRails();
    }
    _failure(message) {
        this._hide();
        const proc = this._proc;
        this._resetClient();
        if (proc) stopOwned(proc);
        if (this._enabled) Main.notify('Pentad Tools', message);
    }
    _resetClient() {
        this._clearFocus();
        removeSource(this._startTimer); this._startTimer = 0;
        removeSource(this._geometryTimer); this._geometryTimer = 0;
        this._io?.cancel(); this._io = null;
        if (this._window && this._windowSignal) this._window.disconnect(this._windowSignal);
        this._windowSignal = 0;
        this._window = null; this._owner = null; this._proc = null;
        this._desiredOpen = false; this._focus = false; this._inhibited = false;
    }
    disable() {
        if (!this._enabled) return;
        this._hide();
        this._enabled = false;
        Main.wm.removeKeybinding('toggle-tools');
        for (const [obj, id] of this._signals) obj.disconnect(id);
        this._signals = [];
        this._clearRails();
        const proc = this._proc;
        this._resetClient();
        if (proc) stopOwned(proc);
        this._settings = null;
    }
}
