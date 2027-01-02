"""Presentation shared with ToolsWindow; only surface-specific behavior lives here."""
from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import QApplication, QWidget
from .appearance import Button
from .gui import Window, local_drop
from .panel import box, label, fits
from .catalog import TOOLS


class Sidebar(Window):
    def __init__(self, paths=()):
        super().__init__(paths)
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.resize(390, 760)
        heading = QWidget()
        layout = box(heading, gap=self.density.gap_x,horizontal=True)
        layout.addWidget(label("Tools", "heading"), 1)
        close = Button("Close", self.request_close, "small")
        close.set_density(self.density)
        close.setAccessibleName("Close Tools sidebar")
        self.close_button = close
        self.heading_layout = layout
        layout.addWidget(close)
        self.centralWidget().layout().insertWidget(0, heading)
        # A full-height rail must not vertically distribute controls/results
        # over a large monitor; keep the shared editor content at the top.
        self.editor.widget().layout().addStretch(1)
        self._keyboard_callback = None
        self._keyboard_enabled = False
        self._activation_deadline = QTimer(self)
        self._activation_deadline.setSingleShot(True)
        self._activation_deadline.timeout.connect(self.release_unfocused_keyboard)
        QApplication.instance().installEventFilter(self)

    def request_close(self):
        self.close()

    def keyboard_available(self):
        return True

    def bind_keyboard(self, callback, focus=False):
        self._keyboard_callback = callback
        self._keyboard_enabled = focus
        if focus:
            self._activation_deadline.start(1000)

    def release_unfocused_keyboard(self):
        if self._keyboard_enabled and not self.isActiveWindow():
            self.set_keyboard_enabled(False)

    def set_keyboard_enabled(self, enabled):
        if self._keyboard_callback is None or self._keyboard_enabled == enabled:
            return
        if self._keyboard_callback(enabled):
            self._keyboard_enabled = enabled
            if enabled:
                self._activation_deadline.start(1000)
            else:
                self._activation_deadline.stop()
        else:
            # Never keep an unknown keyboard role active after a bridge failure.
            self._keyboard_callback = None
            self._keyboard_enabled = False
            self.close()

    def eventFilter(self, watched, event):
        # Never intercept the desktop or a separate native file picker.
        inside = isinstance(watched, QWidget) and watched.window() is self
        if (inside and event.type() == QEvent.MouseButtonPress
                and event.spontaneous() and event.button() == Qt.LeftButton and self.keyboard_available()):
            self.set_keyboard_enabled(True)
        elif watched is self and event.type() in (QEvent.WindowDeactivate, QEvent.Hide, QEvent.Close):
            self.set_keyboard_enabled(False)
        if inside and event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.request_close()
            return True
        return super().eventFilter(watched, event)

    def watch_screen(self, app, handle):
        self._screen = handle.screen()
        app.screenRemoved.connect(lambda screen: self.close() if screen == self._screen else None)

    def dragEnterEvent(self, event):
        # A Wayland MIME offer describes formats without transferring URI data.
        # Do not call urls(), retrieveData(), or inspect paths before explicit drop.
        if self.job or not event.possibleActions() & Qt.CopyAction or not event.mimeData().hasFormat("text/uri-list"):
            event.ignore()
            return
        self.notice.setText("Release to add local files. Choose a tool before running.")
        self.notice.show()
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragMoveEvent(self, event):
        if not self.job and event.possibleActions() & Qt.CopyAction and event.mimeData().hasFormat("text/uri-list"):
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def action_at(self, position):
        if self.operation:
            return None
        hit = self.catalog.childAt(self.catalog.mapFrom(self, position))
        for index, tile in enumerate(self.catalog.tiles):
            if hit is tile:
                return self.catalog.presets[index][1:]
        for name, row in self.catalog.rows.items():
            if hit is row and name in self.catalog.targets:
                return self.catalog.targets[name], self.catalog.target_values[name]
        return None

    def dropEvent(self, event):
        target = self.action_at(event.position().toPoint())
        self.dragLeaveEvent(event)
        if self.job or not event.possibleActions() & Qt.CopyAction or not event.mimeData().hasFormat("text/uri-list"):
            event.ignore()
            return
        # First and only request for the payload. Shared strict URL validator + add_files.
        paths = local_drop(event.mimeData())
        if not paths or not self.add_files(paths):
            self.reject_files()
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if target and fits(TOOLS[target[0]], self.paths()):
            self.choose(*target)
