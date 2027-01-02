"""Read-only platform appearance events; optional XDG portal and Qt hints."""
import os
import re
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, SLOT, Slot, Signal, QTimer, Qt
from PySide6.QtGui import QColor,QGuiApplication,QPalette
from PySide6.QtWidgets import QStyleFactory
from .theme import MODES, dark_surface, portal_value, resolve, parse_gtk_snapshot, parse_qt_snapshot
from .density import DEFAULT, resolve_density
from .qt_density import current_native_metrics, capture_native_style

SERVICE='org.freedesktop.portal.Desktop'
PATH='/org/freedesktop/portal/desktop'
INTERFACE='org.freedesktop.portal.Settings'
NAMESPACE='org.freedesktop.appearance'
KEYS=('color-scheme','accent-color','contrast')

try:
    from PySide6.QtDBus import (QDBusArgument,QDBusConnection,QDBusMessage,
        QDBusPendingCallWatcher,QDBusServiceWatcher,QDBusVariant)
except ImportError: # QtDBus is optional for the standalone application.
    QDBusConnection=None
    QDBusArgument=QDBusVariant=None


def unwrap(value):
    # Settings.Read v1 returns a nested variant; SettingChanged has one layer.
    for _ in range(2):
        if QDBusVariant is not None and isinstance(value,QDBusVariant):
            value=value.variant()
        else:
            break
    # QtDBus in PySide6 cannot safely enter a read-only structure (its binding
    # chooses the writing overload). Leave it typed; the observer handles only
    # the exact appearance RGB structure via a bounded GVariant reader.
    return value


_FLOAT=r'(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)'
_RGB_TEXT=re.compile(r'\(\s*(<{1,2})\s*\(\s*(?:double\s+)?('+_FLOAT+r')\s*,\s*(?:double\s+)?('+_FLOAT+r')\s*,\s*(?:double\s+)?('+_FLOAT+r')\s*\)\s*(>{1,2})\s*,\s*\)')


def parse_gvariant_rgb(raw):
    if not isinstance(raw,bytes) or len(raw)>512: return None
    try: match=_RGB_TEXT.fullmatch(raw.decode('ascii').strip())
    except UnicodeError: return None
    if not match or len(match[1])!=len(match[5]): return None
    try: return portal_value('accent-color',tuple(float(match[i]) for i in (2,3,4)))
    except ValueError: return None


class PortalAppearance(QObject):
    changed=Signal()

    def __init__(self,parent=None):
        super().__init__(parent)
        self.values={}
        self._bus=None; self._watcher=None; self._pending={}
        self._generation={key:0 for key in KEYS}
        self._closed=False
        self._accent_timer=QTimer(self); self._accent_timer.setSingleShot(True)
        self._accent_timer.timeout.connect(self._read_accent)
        self._accent_proc=None; self._accent_requested_generation=None

    def start(self,bus=None):
        if QDBusConnection is None or self._closed: return False
        if bus is None:
            if not os.environ.get('DBUS_SESSION_BUS_ADDRESS'): return False
            bus=QDBusConnection.sessionBus()
        if not bus.isConnected(): return False
        try:
            if not bus.connect(SERVICE,PATH,INTERFACE,'SettingChanged',self,
                               SLOT('settingChanged(QString,QString,QDBusVariant)')): return False
            self._bus=bus
            self._watcher=QDBusServiceWatcher(SERVICE,bus,
                QDBusServiceWatcher.WatchModeFlag.WatchForOwnerChange,self)
            self._watcher.serviceOwnerChanged.connect(self.ownerChanged)
            self._read_all()
            return True
        except (RuntimeError,TypeError,AttributeError):
            self.close(); return False

    def _read_all(self):
        if not self._bus or self._closed: return
        self._cancel_pending()
        for key in KEYS:
            self._generation[key]+=1; generation=self._generation[key]
            msg=QDBusMessage.createMethodCall(SERVICE,PATH,INTERFACE,'Read')
            msg.setArguments([NAMESPACE,key])
            call=QDBusPendingCallWatcher(self._bus.asyncCall(msg,1200),self)
            self._pending[key]=call
            call.finished.connect(lambda watcher,k=key,g=generation:self._done(k,g,watcher))
            if call.isFinished():
                QTimer.singleShot(0,lambda k=key,g=generation,w=call:self._done(k,g,w))

    def _done(self,key,generation,watcher):
        if self._closed or self._pending.get(key) is not watcher: return
        self._pending.pop(key,None)
        try:
            reply=watcher.reply(); args=reply.arguments()
            if generation==self._generation[key]:
                self._set(key,args[0] if reply.type()==QDBusMessage.MessageType.ReplyMessage and len(args)==1 else None)
        except (RuntimeError,TypeError,AttributeError):
            if generation==self._generation[key]: self._set(key,None)
        finally: watcher.deleteLater()

    def _set(self,key,value):
        if key not in KEYS: return
        try:
            value=unwrap(value)
            typed_rgb=(key=='accent-color' and QDBusArgument is not None and isinstance(value,QDBusArgument)
                       and value.currentSignature()=='(ddd)')
        except (RuntimeError,TypeError,AttributeError):
            value=None; typed_rgb=False
        if typed_rgb:
            # Session portal sent the correct typed tuple. Qt's binding cannot
            # safely decode it, so read that one public setting with the distro
            # GLib client, never a shell or a user-supplied argument. Event-only.
            self._accent_requested_generation=self._generation['accent-color']
            self._accent_timer.start(80)
            return
        if key=='accent-color':
            self._accent_requested_generation=None; self._accent_timer.stop()
        self._publish(key,portal_value(key,value))

    def _publish(self,key,parsed):
        if self.values.get(key)!=parsed:
            self.values[key]=parsed; self.changed.emit()

    def _read_accent(self):
        if self._closed or self._accent_requested_generation!=self._generation['accent-color']: return
        if self._accent_proc is not None: return # its completion reschedules only if newer signal arrived
        binary=Path('/usr/bin/gdbus')
        if not binary.is_file() or not os.access(binary,os.X_OK):
            self._publish('accent-color',None); return
        generation=self._generation['accent-color']
        proc=QProcess(self); self._accent_proc=proc
        output=bytearray(); failed=[False]
        env=QProcessEnvironment.systemEnvironment(); env.insert('LC_ALL','C'); proc.setProcessEnvironment(env)
        proc.setStandardErrorFile(QProcess.nullDevice())
        timeout=QTimer(proc); timeout.setSingleShot(True); timeout.timeout.connect(proc.kill)
        def drain():
            chunk=bytes(proc.readAllStandardOutput())
            if len(output)+len(chunk)>512:
                failed[0]=True; proc.kill()
            elif not failed[0]: output.extend(chunk)
        def done(*_):
            if self._accent_proc is not proc: return
            self._accent_proc=None; timeout.stop(); drain()
            if not self._closed:
                if generation==self._generation['accent-color']:
                    result=parse_gvariant_rgb(bytes(output)) if not failed[0] and proc.exitCode()==0 and proc.exitStatus()==QProcess.NormalExit else None
                    self._publish('accent-color',result)
                elif self._accent_requested_generation==self._generation['accent-color']:
                    self._accent_timer.start(80)
            proc.deleteLater()
        proc.readyReadStandardOutput.connect(drain)
        proc.finished.connect(done)
        proc.errorOccurred.connect(lambda error: done() if error==QProcess.FailedToStart else None)
        proc.start(str(binary),['call','--session','--timeout','1','--dest',SERVICE,'--object-path',PATH,
            '--method',INTERFACE+'.Read',NAMESPACE,'accent-color'])
        timeout.start(1300)

    def _stop_accent(self):
        self._accent_timer.stop(); self._accent_requested_generation=None
        proc=self._accent_proc; self._accent_proc=None
        if proc is not None:
            proc.finished.connect(proc.deleteLater); proc.kill()

    @Slot(str,str,'QDBusVariant')
    def settingChanged(self,namespace,key,value):
        if not self._closed and namespace==NAMESPACE and key in KEYS:
            self._generation[key]+=1 # a later signal wins over older async initial reads
            self._set(key,value)

    @Slot(str,str,str)
    def ownerChanged(self,service,old,new):
        if self._closed or service!=SERVICE or old==new: return
        self._cancel_pending(); self._stop_accent()
        for key in KEYS: self._generation[key]+=1
        if self.values:
            self.values.clear(); self.changed.emit()
        if new: self._read_all()

    def _cancel_pending(self):
        for watcher in self._pending.values(): watcher.deleteLater()
        self._pending.clear()

    def close(self):
        self._closed=True; self._cancel_pending(); self._stop_accent()
        if self._bus is not None:
            try: self._bus.disconnect(SERVICE,PATH,INTERFACE,'SettingChanged',self,
                                       SLOT('settingChanged(QString,QString,QDBusVariant)'))
            except (RuntimeError,TypeError): pass
        if self._watcher is not None: self._watcher.deleteLater()
        self._watcher=None; self._bus=None


class NativeGtkAppearance(QObject):
    """Optional GNOME real GTK/libadwaita semantic colors, refreshed only on events."""
    changed=Signal()

    def __init__(self,parent=None):
        super().__init__(parent)
        desktop=os.environ.get('XDG_CURRENT_DESKTOP','').casefold().split(':')
        self.enabled=('gnome' in desktop and QGuiApplication.platformName() in ('wayland','xcb'))
        self.snapshot=None; self._closed=False; self._proc=None; self._generation=0
        self._timer=QTimer(self); self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._read)

    def schedule(self):
        if self._closed or not self.enabled: return
        self._generation+=1; self._timer.start(self._debounce_ms())

    def _debounce_ms(self): return 160

    def _invocation(self): return Path('/usr/bin/python3'),Path(__file__).with_name('native_gtk_colors.py')

    def _parse(self,raw): return parse_gtk_snapshot(raw)

    def _environment(self):
        env=QProcessEnvironment.systemEnvironment()
        env.remove('WAYLAND_SOCKET'); env.insert('LC_ALL','C')
        env.insert('GDK_BACKEND','wayland' if QGuiApplication.platformName()=='wayland' else 'x11')
        return env

    def _read(self):
        if self._closed or self._proc is not None: return
        binary,helper=self._invocation()
        if not binary.is_file() or not helper.is_file():
            if self.snapshot is not None:
                self.snapshot=None; self.changed.emit()
            return
        generation=self._generation; proc=QProcess(self); self._proc=proc
        output=bytearray(); failed=[False]
        # The sampler uses the standard session display, never the adapter's private Wayland FD.
        proc.setProcessEnvironment(self._environment()); proc.setStandardErrorFile(QProcess.nullDevice())
        timeout=QTimer(proc); timeout.setSingleShot(True); timeout.timeout.connect(proc.kill)
        def drain():
            chunk=bytes(proc.readAllStandardOutput())
            if len(output)+len(chunk)>2048:
                failed[0]=True; proc.kill()
            elif not failed[0]: output.extend(chunk)
        def done(*_):
            if self._proc is not proc: return
            self._proc=None; timeout.stop(); drain()
            if not self._closed:
                if generation==self._generation:
                    result=self._parse(bytes(output)) if not failed[0] and proc.exitCode()==0 and proc.exitStatus()==QProcess.NormalExit else None
                    if result!=self.snapshot:
                        self.snapshot=result; self.changed.emit()
                else: self._timer.start(100)
            proc.deleteLater()
        proc.readyReadStandardOutput.connect(drain); proc.finished.connect(done)
        proc.errorOccurred.connect(lambda error: done() if error==QProcess.FailedToStart else None)
        proc.start(str(binary),['-I',str(helper)]); timeout.start(1800)

    def close(self):
        self._closed=True; self._timer.stop()
        proc=self._proc; self._proc=None
        if proc is not None:
            proc.finished.connect(proc.deleteLater); proc.kill()


class NativeQtAppearance(NativeGtkAppearance):
    """KDE emits paletteChanged even if existing Qt's cached accent stays stale.

    Sample the same real Qt backend in a fresh short-lived, unmapped application
    after a genuine event. No polling, second platform plugin or settings writes.
    """
    def __init__(self,parent=None):
        super().__init__(parent)
        desktop=os.environ.get('XDG_CURRENT_DESKTOP','').casefold().split(':')
        self.enabled=('kde' in desktop and QGuiApplication.platformName() in ('wayland','xcb'))

    def _debounce_ms(self): return 300

    def _invocation(self):
        # Do not resolve the interpreter symlink: retain the exact venv when
        # the standalone application is installed in one. KDE layer host is native.
        return Path(sys.executable),Path(__file__).with_name('native_qt_colors.py')

    def _parse(self,raw): return parse_qt_snapshot(raw,QGuiApplication.platformName())

    def _environment(self):
        env=QProcessEnvironment.systemEnvironment()
        env.remove('WAYLAND_SOCKET');env.insert('LC_ALL','C')
        env.insert('QT_QPA_PLATFORM',QGuiApplication.platformName())
        return env


def stock_palette(palette):
    """True when no desktop or user theme has changed the palette Qt ships with."""
    style=QStyleFactory.create('Fusion')
    if style is None: return False
    shipped=style.standardPalette(); roles=QPalette.ColorRole
    return all(palette.color(role)==shipped.color(role) for role in
               (roles.Window,roles.WindowText,getattr(roles,'Accent',roles.Highlight)))


class SystemAppearance(QObject):
    changed=Signal(object)
    densityChanged=Signal(object)

    def __init__(self,mode='system',parent=None):
        super().__init__(parent)
        self.mode=mode; self.current=None; self._closed=False; self.density=DEFAULT
        self._timer=QTimer(self); self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.refresh)
        self.portal=PortalAppearance(self); self.portal.changed.connect(self.schedule)
        self.gtk=NativeGtkAppearance(self); self.gtk.changed.connect(self.refresh)
        self.qt_native=NativeQtAppearance(self); self.qt_native.changed.connect(self.refresh)
        self.app=QGuiApplication.instance(); self.hints=self.app.styleHints()
        self._native_geometry=current_native_metrics(self.app); self._geometry_dirty=False
        self._screens=[]
        self.app.screenAdded.connect(self._screen_added); self.app.screenRemoved.connect(self._screen_removed)
        for screen in self.app.screens(): self._screen_added(screen,False)
        self.app.primaryScreenChanged.connect(self.geometry_changed)
        self.app.fontChanged.connect(self.geometry_changed)
        desktop=os.environ.get('XDG_CURRENT_DESKTOP','').casefold().split(':')
        self.native_qt=('kde' in desktop and self.app.platformName() in ('wayland','xcb'))
        self.app.paletteChanged.connect(self.schedule)
        self.hints.colorSchemeChanged.connect(self.schedule)
        # Qt 6.10 adds native accessibility contrast preference; old Qt remains usable.
        self.accessibility=self.hints.accessibility() if hasattr(self.hints,'accessibility') else None
        if self.accessibility is not None and hasattr(self.accessibility,'contrastPreferenceChanged'):
            self.accessibility.contrastPreferenceChanged.connect(self.schedule)
        self.portal.start()
        self.gtk.schedule(); self.qt_native.schedule(); self.refresh()

    def schedule(self,*_):
        if self._closed: return
        self._timer.start(0) # coalesce real events, never poll
        self.gtk.schedule(); self.qt_native.schedule()

    def _screen_added(self,screen,refresh=True):
        if screen not in self._screens:
            self._screens.append(screen)
            screen.logicalDotsPerInchChanged.connect(self.geometry_changed)
        if refresh: self.geometry_changed()

    def _screen_removed(self,screen):
        if screen in self._screens:
            try: screen.logicalDotsPerInchChanged.disconnect(self.geometry_changed)
            except (TypeError,RuntimeError): pass
            self._screens.remove(screen)
        self.geometry_changed()

    def geometry_changed(self,*_):
        if self._closed: return
        self._geometry_dirty=True
        self.schedule()

    def style_changed(self):
        # QSS updates are not native style changes. Only resample when the
        # application's actual selected style changes to a genuine native style.
        style=self.app.style(); name=style.name() if hasattr(style,'name') else style.objectName()
        if name and name.casefold()!='fusion' and name!=self.app.property('pentadNativeStyle'):
            before=self.app.property('pentadNativeStyle'); capture_native_style(self.app)
            if self.app.property('pentadNativeStyle')!=before: self.geometry_changed()

    def set_mode(self,mode):
        if mode not in MODES: raise ValueError('Unsupported appearance mode')
        self.mode=mode; self.refresh()

    def refresh(self):
        if self._closed: return
        if self._geometry_dirty:
            self._geometry_dirty=False; self._native_geometry=current_native_metrics(self.app)
        color_scheme=self.hints.colorScheme()
        scheme='dark' if color_scheme==Qt.ColorScheme.Dark else 'light' if color_scheme==Qt.ColorScheme.Light else None
        palette=self.app.palette(); roles=QPalette.ColorRole
        accent=getattr(roles,'Accent',roles.Highlight)
        def role_color(role):
            value=palette.color(role)
            return value.name(QColor.HexArgb) if value.alpha()!=255 else value.name()
        native={'surface':role_color(roles.Window),'text':role_color(roles.WindowText),
                'accent':role_color(accent),'view':role_color(roles.Base),
                'viewText':role_color(roles.Text),'button':role_color(roles.Button),
                'buttonText':role_color(roles.ButtonText),'highlightedText':role_color(roles.HighlightedText)}
        high=bool(self.accessibility is not None and hasattr(self.accessibility,'contrastPreference') and
                  self.accessibility.contrastPreference()==Qt.ContrastPreference.HighContrast)
        fresh=self.qt_native.snapshot if self.native_qt else None
        if fresh:
            native=fresh['palette']; scheme=fresh['scheme']; high=high or fresh['high_contrast']
        elif not self.native_qt and stock_palette(palette):
            # Qt's built-in gray and blue say nothing about this desktop.
            scheme=scheme or ('dark' if dark_surface(native['surface']) else 'light')
            native={}
        new=resolve(self.mode,qt_scheme=scheme,qt_palette=native,qt_high=high,portal=self.portal.values,gtk_snapshot=self.gtk.snapshot,native_qt=self.native_qt)
        metrics=(self.gtk.snapshot or {}).get('metrics') or (fresh or {}).get('metrics') or self._native_geometry
        density=resolve_density(metrics)
        if density!=self.density:
            self.density=density; self.densityChanged.emit(density)
        if new!=self.current:
            self.current=new; self.changed.emit(new)

    def close(self):
        if self._closed: return
        self._closed=True
        self._timer.stop(); self.portal.close(); self.gtk.close(); self.qt_native.close()
        for screen in self._screens:
            try: screen.logicalDotsPerInchChanged.disconnect(self.geometry_changed)
            except (TypeError,RuntimeError): pass
        self._screens.clear()
        for sig,slot in ((self.app.screenAdded,self._screen_added),(self.app.screenRemoved,self._screen_removed),
                         (self.app.primaryScreenChanged,self.geometry_changed),(self.app.fontChanged,self.geometry_changed)):
            try: sig.disconnect(slot)
            except (TypeError,RuntimeError): pass
        for signal in (self.app.paletteChanged,self.hints.colorSchemeChanged):
            try: signal.disconnect(self.schedule)
            except (RuntimeError,TypeError): pass
        if self.accessibility is not None and hasattr(self.accessibility,'contrastPreferenceChanged'):
            try: self.accessibility.contrastPreferenceChanged.disconnect(self.schedule)
            except (RuntimeError,TypeError): pass
