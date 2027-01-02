"""Where the side panel can live on this desktop, and how it gets there.

`layer`: a wlr-layer-shell overlay through the system's LayerShellQt library.
`x11`:   a frameless window kept above the others, on X11 or through XWayland.
`""`:    neither; the ordinary window opens instead.
"""

import ctypes
import os
from pathlib import Path

LAYER_SHELL = b"zwlr_layer_shell_v1"
TOP, BOTTOM, LEFT = 1, 2, 4
OVERLAY, EXCLUSIVE, ON_DEMAND = 3, 1, 2
_library = None


def advertises(name):
    """Ask the compositor for its list of protocols, before Qt connects to it."""
    try:
        wl = ctypes.CDLL("libwayland-client.so.0")
        wl.wl_display_connect.restype = wl.wl_proxy_marshal_constructor.restype = ctypes.c_void_p
        wl.wl_display_connect.argtypes = [ctypes.c_char_p]
        wl.wl_proxy_marshal_constructor.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        wl.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        wl.wl_proxy_destroy.argtypes = wl.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
        wl.wl_display_disconnect.argtypes = [ctypes.c_void_p]
        interface = ctypes.addressof(ctypes.c_char.in_dll(wl, "wl_registry_interface"))
    except (OSError, AttributeError, ValueError):
        return False
    display = wl.wl_display_connect(None)
    if not display:
        return False
    found = []
    seen = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)(
        lambda _data, _registry, _id, interface_name, _version: found.append(interface_name))
    gone = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)(lambda *_: None)
    listener = (ctypes.c_void_p * 2)(ctypes.cast(seen, ctypes.c_void_p), ctypes.cast(gone, ctypes.c_void_p))
    try:
        # wl_display.get_registry is request 1 of the core protocol.
        registry = wl.wl_proxy_marshal_constructor(display, 1, interface, None)
        if not registry:
            return False
        wl.wl_proxy_add_listener(registry, listener, None)
        wl.wl_display_roundtrip(display)
        wl.wl_proxy_destroy(registry)
    finally:
        wl.wl_display_disconnect(display)
    return name in found


def built_for(library, version):
    """Whether a library of the distribution was built for this Qt, as far as the files tell.

    Not every distribution puts the Qt version into the symbols, so the loader can accept
    a library that then crashes. Next to it lies the Qt it was built for."""
    beside = (library.parent / "libQt6Core.so.6").resolve().name.partition(".so.")[2]
    return beside.split(".")[:2] == version.split(".")[:2]


def own_qt():
    """PySide6 from PyPI brings its own Qt; the one of a distribution uses the system's."""
    import PySide6
    from PySide6.QtCore import QLibraryInfo

    libraries = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath)).resolve()
    return Path(PySide6.__file__).resolve().parent in libraries.parents


def loaded_from(name):
    for line in Path("/proc/self/maps").read_text().splitlines():
        path = line.partition("/")[2]
        if path.rpartition("/")[2].startswith(name):
            return Path("/" + path)
    return None


def layer_library():
    """LayerShellQt, if it fits the Qt already loaded."""
    global _library
    if _library is not None:
        return _library
    from PySide6.QtCore import QLibraryInfo, qVersion
    import PySide6.QtGui  # noqa: F401  Qt's own libraries have to be there first.

    try:
        client = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath)) / "libQt6WaylandClient.so.6"
        if client.is_file():
            ctypes.CDLL(str(client), mode=ctypes.RTLD_GLOBAL)
        lib = ctypes.CDLL("libLayerShellQtInterface.so.6")
        if own_qt():
            path = loaded_from("libLayerShellQtInterface.so")
            if not path or not built_for(path, qVersion()):
                return None
        prefix = "_ZN12LayerShellQt6Window"
        calls = {
            "get": (prefix + "3getEP7QWindow", ctypes.c_void_p),
            "anchors": (prefix + "10setAnchorsE6QFlagsINS0_6AnchorEE", ctypes.c_int),
            "layer": (prefix + "8setLayerENS0_5LayerE", ctypes.c_int),
            "keyboard": (prefix + "24setKeyboardInteractivityENS0_21KeyboardInteractivityE", ctypes.c_int),
            "zone": (prefix + "16setExclusiveZoneEi", ctypes.c_int),
            "scope": (prefix + "8setScopeERK7QString", ctypes.c_void_p),
        }
        found = {}
        for key, (symbol, kind) in calls.items():
            call = getattr(lib, symbol)
            call.argtypes = [kind] if key == "get" else [ctypes.c_void_p, kind]
            call.restype = ctypes.c_void_p if key == "get" else None
            found[key] = call
        # Newer versions can leave the choice of the screen to the compositor.
        active = getattr(lib, prefix + "26setWantsToBeOnActiveScreenEb", None)
        if active is not None:
            active.argtypes, active.restype = [ctypes.c_void_p, ctypes.c_bool], None
        found["active"] = active
    except (OSError, AttributeError):
        return None
    _library = found
    return found


def x11_ready():
    if not os.environ.get("DISPLAY"):
        return False
    try:
        # Qt's X11 platform ends the program when this library is missing.
        ctypes.CDLL("libxcb-cursor.so.0")
        return True
    except OSError:
        return False


def choose():
    """Pick the surface before the application exists; may select Qt's platform."""
    asked = os.environ.get("QT_QPA_PLATFORM", "")
    if asked and not asked.startswith("wayland"):
        return "x11" if asked.startswith("xcb") else ""
    if os.environ.get("WAYLAND_DISPLAY"):
        if advertises(LAYER_SHELL) and layer_library():
            os.environ["QT_QPA_PLATFORM"] = "wayland"
            return "layer"
        if asked:
            return ""
    if x11_ready():
        os.environ["QT_QPA_PLATFORM"] = "xcb"
        return "x11"
    return ""


class _String(ctypes.Structure):
    """A QString over constant characters: no header, a pointer, a length."""

    _fields_ = [("header", ctypes.c_void_p), ("text", ctypes.c_void_p), ("size", ctypes.c_ssize_t)]


_SCOPE = ctypes.create_string_buffer("pentad-tools".encode("utf-16-le") + b"\0\0")
_scope = _String(None, ctypes.addressof(_SCOPE), len("pentad-tools"))


def attach(handle):
    """Give a window that is not shown yet the overlay role at the left edge."""
    import shiboken6

    lib = layer_library()
    layer = lib and lib["get"](shiboken6.getCppPointer(handle)[0])
    if not layer:
        return False
    lib["anchors"](layer, TOP | BOTTOM | LEFT)
    lib["layer"](layer, OVERLAY)
    lib["keyboard"](layer, ON_DEMAND)
    lib["zone"](layer, 0)
    lib["scope"](layer, ctypes.addressof(_scope))
    if lib["active"]:
        lib["active"](layer, True)
    return True


def hold_keyboard(handle, hold):
    """Insist on the keys, or let a click decide who gets them."""
    import shiboken6

    lib = layer_library()
    lib["keyboard"](lib["get"](shiboken6.getCppPointer(handle)[0]), EXCLUSIVE if hold else ON_DEMAND)
