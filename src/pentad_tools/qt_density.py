"""Read directly from a genuine Qt QStyle, before Tools chooses its own paint style."""
from PySide6.QtWidgets import QStyleFactory
from .density import clean_metrics
from .native_qt_colors import read_native_metrics


def read_metrics(style,font):
    return clean_metrics(read_native_metrics(style,font))


def capture_native_style(app):
    """Retain genuine original style name, not a dangling owned QStyle pointer."""
    if app.platformName() not in ('wayland','xcb'): return
    style=app.style(); name=style.name() if hasattr(style,'name') else style.objectName()
    if isinstance(name,str) and name and name.casefold()!='fusion' and name.casefold() in {k.casefold() for k in QStyleFactory.keys()}:
        app.setProperty('pentadNativeStyle',name)
        app.setProperty('pentadNativeMetrics',read_metrics(style,app.font()) or {})


def current_native_metrics(app):
    name=app.property('pentadNativeStyle')
    if not name or app.platformName() not in ('wayland','xcb'): return None
    # Creating the same native QStyle object is bounded and does not apply it to
    # the application; preserve custom Pentad rendering and never map a window.
    style=QStyleFactory.create(name)
    if style is None: return clean_metrics(app.property('pentadNativeMetrics'))
    try: return read_metrics(style,app.font())
    finally: style.deleteLater()
