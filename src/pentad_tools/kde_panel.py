"""Optional KDE Wayland layer surface, sharing exactly the standalone Tools engine."""

import ctypes
import fcntl
import hashlib
import os
import re
from pathlib import Path
import stat
import subprocess
import sys

NATIVE_DIR = Path("/usr/lib/pentad-tools-kde")
FALLBACK = "Run pentad-tools gui for the explicitly standalone application."
ABI_PACKAGES = ("qt6-base", "qt6-wayland", "layer-shell-qt", "pyside6", "shiboken6")
CUSTOM_LIBRARY_PATHS = ("LD_PRELOAD", "LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH")


def parse_abi_inventory(data):
    """Strict five-package native package-version inventory, no extra names."""
    if len(data) > 1024:
        raise ValueError("ABI inventory is too large")
    versions = {}
    for line in data.decode("ascii").splitlines():
        match = re.fullmatch(r"([a-z0-9-]+) ([A-Za-z0-9.:+_~-]+)", line)
        if not match or match[1] not in ABI_PACKAGES or match[1] in versions:
            raise ValueError("Invalid or duplicated ABI package record")
        versions[match[1]] = match[2]
    if set(versions) != set(ABI_PACKAGES):
        raise ValueError("Incomplete native ABI package inventory")
    return versions


def verified_abi_stamp(path, run=subprocess.run):
    """Validate complete distro revisions before loading the native library."""
    try:
        with path.open("rb") as stamp:
            data = stamp.read(1025)
        expected = parse_abi_inventory(data)
        result = run(["/usr/bin/pacman", "-Q", *ABI_PACKAGES], capture_output=True,
                     timeout=3, check=False, env={"PATH": "/usr/bin", "LC_ALL": "C"})
        if result.returncode or parse_abi_inventory(result.stdout) != expected:
            return ""
        return hashlib.sha256(data).hexdigest()
    except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
        return ""



def session_error(environ):
    desktops = environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    if "kde" not in desktops or environ.get("XDG_SESSION_TYPE", "").lower() != "wayland":
        return "The KDE sidebar requires a Plasma Wayland session."
    if not environ.get("WAYLAND_DISPLAY"):
        return "No Wayland display is available."
    if environ.get("QT_QPA_PLATFORM", "wayland") not in ("wayland", "wayland-egl"):
        return "The KDE sidebar requires the native Wayland Qt platform."
    if any(environ.get(key) for key in CUSTOM_LIBRARY_PATHS):
        return "Custom native-library/plugin paths are not supported by the KDE adapter."
    return ""


def probe(run=subprocess.run):
    try:
        result = run([str(NATIVE_DIR / "pentad-kde-probe")], capture_output=True,
                     text=True, timeout=3, check=False)
        return result.returncode == 0 and int(result.stdout.strip()) >= 4
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def runtime_error(library_path, version, pyside_path, environ, maps):
    # Loading a system plugin into pip-bundled Qt is unsupported even when the
    # versions match. Native paths and loaded libraries must all agree.
    if any(environ.get(key) for key in CUSTOM_LIBRARY_PATHS):
        return "Custom native-library/plugin paths are not supported by the KDE adapter."
    if Path(library_path).resolve() != Path("/usr/lib") or not Path(pyside_path).resolve().is_relative_to(Path("/usr/lib")):
        return "Use distribution-native PySide6 and Qt, not a pip/virtual-environment Qt."
    if any("/libQt6" in line and "(deleted)" in line for line in maps.splitlines()):
        return "Qt was replaced while this process was running. Restart after the package update."
    qt_libs = {Path(line.split()[-1]).resolve() for line in maps.splitlines()
               if "/libQt6" in line and line.split()[-1].startswith("/")}
    if any(lib.parent != Path("/usr/lib") for lib in qt_libs):
        return "The process contains Qt libraries from multiple locations."
    libs = {lib for lib in qt_libs if lib.name.startswith("libQt6Core.so")}
    expected = Path(f"/usr/lib/libQt6Core.so.{version}").resolve()
    if not expected.is_file() or libs != {expected}:
        return "The loaded Qt Core ABI is not the expected single native library."
    return ""


def report(message):
    print(f"Pentad Tools KDE: {message}\n{FALLBACK}", file=sys.stderr)
    return 2


def acquire_edge_lock(runtime_dir):
    # One opt-in rail per login session, without a background daemon/service.
    path = Path(runtime_dir)
    if not path.is_absolute():
        raise OSError("Missing absolute runtime directory")
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("Unsafe runtime directory")
    fd = os.open(path / "pentad-tools-kde-edge.lock", os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise OSError("Unsafe edge lock file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise


def launch(files, focus=False, edge=False):
    if edge and (focus or files):
        return report("The passive drag edge starts without keyboard focus or preselected files.")
    error = session_error(os.environ)
    if error:
        return report(error)
    lock = None
    if edge:
        try:
            lock = acquire_edge_lock(os.environ.get("XDG_RUNTIME_DIR", ""))
        except OSError:
            return report("The drag edge is already running or the login runtime directory is unavailable.")
    try:
        return _launch(files, focus, edge)
    finally:
        if lock is not None:
            os.close(lock)


def _launch(files, focus, edge):
    error = session_error(os.environ)
    if error:
        return report(error)
    stamp = verified_abi_stamp(NATIVE_DIR / "abi-stamp.txt")
    if not stamp:
        return report("Native Qt/Wayland/LayerShellQt/PySide6 package revisions differ from the build. Rebuild the adapter.")
    if not probe():
        return report("The native helper or KWin layer-shell v4+ is unavailable.")
    try:
        import PySide6
        import shiboken6
        from PySide6.QtCore import QLibraryInfo, qVersion
        from PySide6.QtWidgets import QApplication
        from .kde_window import Sidebar
        from .kde_edge import EdgeSidebar, RAIL_WIDTH
        if edge:
            from .kde_edge_lock import KdeLockGuard
    except ImportError as exc:
        return report(f"Distribution-native Qt bindings are missing: {exc}")
    try:
        maps = Path("/proc/self/maps").read_text()
    except OSError:
        return report("Cannot verify the native Qt runtime.")
    error = runtime_error(QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath), qVersion(),
                          PySide6.__file__, os.environ, maps)
    if error:
        return report(error)
    try:
        # Load the distribution-owned bridge only, and never unload it while Qt lives.
        bridge = ctypes.CDLL(str(NATIVE_DIR / "libpentad-kde-layer.so"), mode=ctypes.RTLD_LOCAL)
        bridge.pentad_kde_qt_version.restype = ctypes.c_char_p
        if bridge.pentad_kde_qt_version().decode() != qVersion():
            return report("The sidebar was built against a different Qt ABI. Rebuild the adapter.")
        bridge.pentad_kde_abi_stamp.restype = ctypes.c_char_p
        if bridge.pentad_kde_abi_stamp().decode() != stamp:
            return report("Native bridge does not match the verified ABI build inventory. Rebuild the adapter.")
        bridge.pentad_kde_adapter_api.restype = ctypes.c_int
        if bridge.pentad_kde_adapter_api() != 4:
            return report("The native sidebar bridge API is incompatible. Rebuild the adapter.")
        configure = bridge.pentad_kde_configure
        configure.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        configure.restype = ctypes.c_int
        keyboard = bridge.pentad_kde_keyboard
        keyboard.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        keyboard.restype = ctypes.c_int
        resize_rail = bridge.pentad_kde_resize_rail
        resize_rail.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        resize_rail.restype = ctypes.c_int
    except (OSError, AttributeError, UnicodeError) as exc:
        return report(f"Native sidebar bridge unavailable: {exc}")
    app = QApplication(["pentad-tools-kde", "-platform", "wayland"])
    if not app.platformName().startswith("wayland"):
        return report("Qt did not start its Wayland platform.")
    from .qt_density import capture_native_style
    capture_native_style(app)
    app.setStyle("Fusion")
    app.setApplicationName("Pentad Tools Sidebar")
    app.setDesktopFileName("com.github.maxxxbond.PentadTools.Sidebar")
    window = EdgeSidebar() if edge else Sidebar(files)
    if edge and window.width() != RAIL_WIDTH:
        return report("Qt did not honor the initial narrow rail geometry; nothing was shown.")
    # Creating the platform handle is not showing/mapping the surface.
    window.winId()
    handle = window.windowHandle()
    if not handle:
        return report("Qt could not create the native surface.")
    app_ptr = shiboken6.getCppPointer(app)[0]
    window_ptr = shiboken6.getCppPointer(handle)[0]
    status = configure(app_ptr, window_ptr, window.width(), int(focus))
    if status:
        window.close()
        return report(f"KWin layer role could not be established ({status}); no ordinary window was shown.")
    window.bind_keyboard(lambda enabled: keyboard(app_ptr, window_ptr, int(enabled)) == 0, focus=focus)
    if edge:
        # Edge shutdown explicitly exits after the shared runner has cancelled.
        # Qt last-window auto-quit must not interrupt that cleanup, and a rail
        # hidden before close may not otherwise generate lastWindowClosed.
        app.setQuitOnLastWindowClosed(False)
        window.bind_exit(lambda: app.exit(0))
        window.bind_edge_resize(lambda width: resize_rail(app_ptr, window_ptr, width) == 0)
        window.lock_guard = KdeLockGuard(window.fail_closed, window)
        try:
            unlocked = window.lock_guard.start()
        except (RuntimeError, TypeError, AttributeError, ValueError):
            unlocked = False
        if not unlocked:
            window.close()
            return report("The KDE screen-locker is active or cannot be verified; no rail was shown.")
    window.watch_screen(app, handle)
    window.show()
    return app.exec()
