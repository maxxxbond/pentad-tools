"""Opt-in single native layer surface: narrow passive rail and confirmed expansion."""

import sys
from PySide6.QtCore import QSize, Qt, QTimer, QRect
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QStackedWidget
from .appearance import Button
from .kde_window import Sidebar

RAIL_WIDTH = 16
PANEL_WIDTH = 390
RESIZE_TIMEOUT_MS = 1500
DRAG_LEAVE_GRACE_MS = 180


class Rail(QAbstractButton):
    """Only a narrow input region: no transparent full-width desktop overlay."""
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Open Pentad Tools sidebar")
        self.setAccessibleDescription("Click or drop local files to reveal the Tools sidebar")
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAcceptDrops(False)

    def sizeHint(self):
        return QSize(RAIL_WIDTH, 160)

    def minimumSizeHint(self):
        return QSize(RAIL_WIDTH, 16)

    def paintEvent(self, event):
        colors = self.window().colors
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor(colors["surface"]))
            painter.fillRect(QRect(max(0, self.width()-3), max(0, self.height()//2-24), 2, 48),
                             QColor(colors["textMuted"]))


class EdgeStack(QStackedWidget):
    # QStackedWidget's normal minimum includes every page, even hidden pages.
    # The rail must be able to fit without imposing the expanded UI's minimum.
    def minimumSizeHint(self):
        return QSize(0, 0)

    def sizeHint(self):
        return self.currentWidget().sizeHint() if self.currentWidget() else QSize(RAIL_WIDTH, 16)


class EdgeSidebar(Sidebar):
    def __init__(self):
        self._edge_ready = False
        self._edge_state = "rail"
        self._resize_callback = None
        self._drag_active = False
        self._opened_for_drag = False
        self._dropping = False
        self._collapse_on_finish = False
        self._shutdown_started = False
        self._exit_callback = None
        self._exit_scheduled = False
        super().__init__()
        self.close_button.setText("Hide")
        self.close_button.setAccessibleName("Hide Tools sidebar")
        disable = Button("Disable edge", self.close, "small")
        disable.set_density(self.density)
        disable.setAccessibleName("Disable Tools drag edge for this session")
        self.heading_layout.insertWidget(self.heading_layout.count()-1, disable)
        self._full_page = self.takeCentralWidget()
        self._rail = Rail()
        self._rail.clicked.connect(lambda: self.expand(for_drag=False))
        self._edge_stack = EdgeStack()
        self._edge_stack.addWidget(self._rail)
        self._edge_stack.addWidget(self._full_page)
        self._edge_stack.setCurrentWidget(self._rail)
        self.setCentralWidget(self._edge_stack)
        self.setMinimumSize(RAIL_WIDTH, 0)
        self.setMaximumWidth(RAIL_WIDTH)
        self.resize(RAIL_WIDTH, 760)
        self._transition_deadline = QTimer(self)
        self._transition_deadline.setSingleShot(True)
        self._transition_deadline.timeout.connect(lambda: self.fail_closed("Compositor did not confirm the requested rail width."))
        self._leave_deadline = QTimer(self)
        self._leave_deadline.setSingleShot(True)
        self._leave_deadline.timeout.connect(self.collapse_if_drag_left)
        self.finished.connect(self.finish_requested_collapse)
        self.finished.connect(self._exit_if_idle)
        self._edge_ready = True

    def bind_edge_resize(self, callback):
        self._resize_callback = callback

    def bind_exit(self, callback):
        # One application-owned edge process, not an embedded widget. Exit its
        # event loop explicitly because hiding before close can suppress Qt's
        # lastWindowClosed signal (observed under native KWin on lock).
        self._exit_callback = callback

    def _exit_if_idle(self, *_):
        if self._shutdown_started and not self.job and self._exit_callback and not self._exit_scheduled:
            self._exit_scheduled = True
            QTimer.singleShot(0, self._exit_callback)

    def closeEvent(self, event):
        if self._shutdown_started and self.job:
            # Cancellation has already been requested. A repeated close must
            # not send a second signal into the worker's cleanup handler.
            event.ignore()
            return
        self._shutdown_started = True
        self._edge_state = "failed"
        self._collapse_on_finish = False
        self._drag_active = False
        self._opened_for_drag = False
        self._transition_deadline.stop()
        self._leave_deadline.stop()
        self._activation_deadline.stop()
        self.setAcceptDrops(False)
        # Do not recurse into Sidebar.close() if the keyboard bridge fails.
        # Unmapping the native role below removes its input regardless.
        try:
            if self._keyboard_enabled and self._keyboard_callback:
                self._keyboard_callback(False)
        except (RuntimeError, ValueError, OSError):
            pass  # role destruction below is the final authority
        finally:
            self._keyboard_enabled = False
            self._keyboard_callback = None
            self.hide()  # withdraw compositor input even while cancellation drains
        super().closeEvent(event)  # shared runner cancellation / atomic cleanup
        self._exit_if_idle()

    def start(self):
        if not self._shutdown_started:
            super().start()

    def add_files(self, paths):
        # A modal picker can unwind after the screen-lock event. Do not retain
        # those files or dispatch a new operation after shutdown has started.
        if self._shutdown_started:
            return False
        return super().add_files(paths)

    def keyboard_available(self):
        return self._edge_ready and self._edge_state == "open"

    def fail_closed(self, reason):
        if self._shutdown_started:
            return
        print(f"Pentad Tools KDE edge: {reason} Closing native rail; reopen explicitly.", file=sys.stderr)
        self._edge_state = "failed"
        self.close()  # closeEvent withdraws input and explicitly exits when idle

    def request_close(self):
        if self._shutdown_started:
            return
        if self.job:
            self._collapse_on_finish = True
            self.stop()
        else:
            self.collapse()

    def finish_requested_collapse(self, _):
        if self._collapse_on_finish:
            self._collapse_on_finish = False
            self.collapse()

    def expand(self, for_drag):
        if self._edge_state != "rail":
            return self._edge_state in ("expanding", "open")
        self._opened_for_drag = for_drag
        self._edge_state = "expanding"
        self.setMaximumWidth(16777215)
        if not self._resize_callback or not self._resize_callback(PANEL_WIDTH):
            self.fail_closed("Layer resize is unavailable.")
            return False
        if self._edge_state == "expanding":
            self._transition_deadline.start(RESIZE_TIMEOUT_MS)
        return True

    def collapse(self):
        if self._edge_state in ("rail", "collapsing", "failed"):
            return
        # A second size request while an expansion configure is in flight can
        # race the pending configure. Destroy the rail rather than accepting a
        # late 390px buffer after we have decided to hide it.
        if self._edge_state == "expanding":
            self.fail_closed("Drag ended before compositor confirmed expansion.")
            return
        self._opened_for_drag = False
        self._drag_active = False
        self._leave_deadline.stop()
        self.clear_hover()
        self.set_keyboard_enabled(False)
        self._edge_state = "collapsing"
        if not self._resize_callback or not self._resize_callback(RAIL_WIDTH):
            self.fail_closed("Layer resize is unavailable.")
            return
        # Keep the existing surface until the compositor confirms narrow geometry.
        if self._edge_state == "collapsing":
            self._transition_deadline.start(RESIZE_TIMEOUT_MS)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._edge_ready:
            return
        width = event.size().width()
        if self._edge_state == "expanding" and width == PANEL_WIDTH:
            self._transition_deadline.stop()
            self._edge_state = "open"
            self._edge_stack.setCurrentWidget(self._full_page)
        elif self._edge_state == "collapsing" and width == RAIL_WIDTH:
            self._transition_deadline.stop()
            self._edge_state = "rail"
            self._edge_stack.setCurrentWidget(self._rail)
            self.setMaximumWidth(RAIL_WIDTH)
        elif ((self._edge_state == "rail" and width != RAIL_WIDTH)
              or (self._edge_state == "open" and width != PANEL_WIDTH)
              or (self._edge_state in ("expanding", "collapsing") and width not in (RAIL_WIDTH, PANEL_WIDTH))):
            self.fail_closed("Unexpected compositor geometry.")

    def eligible(self, event):
        return (not self._shutdown_started and not self.job and bool(event.possibleActions() & Qt.CopyAction)
                and event.mimeData().hasFormat("text/uri-list"))

    def accept_copy(self, event):
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def clear_hover(self):
        for control in [*self.catalog.tiles, *self.catalog.rows.values()]:
            if control.highlighted:
                control.highlighted = False
                control.update()

    def mark_hover(self, event):
        if self._edge_state != "open" or self.operation:
            return
        hit = self.catalog.childAt(self.catalog.mapFrom(self, event.position().toPoint()))
        for control in [*self.catalog.tiles, *self.catalog.rows.values()]:
            highlighted = hit is control
            if highlighted != control.highlighted:
                control.highlighted = highlighted
                control.update()

    def dragEnterEvent(self, event):
        # MIME metadata only; actual URI validity can only be determined at drop.
        if not self.eligible(event) or self._edge_state in ("collapsing", "failed"):
            event.ignore()
            return
        self._leave_deadline.stop()
        self._drag_active = True
        if self._edge_state == "rail" and not self.expand(for_drag=True):
            event.ignore()
            return
        self.mark_hover(event)
        self.accept_copy(event)

    def dragMoveEvent(self, event):
        if not self.eligible(event) or self._edge_state not in ("expanding", "open"):
            event.ignore()
            return
        self._leave_deadline.stop()
        self._drag_active = True
        self.mark_hover(event)
        self.accept_copy(event)

    def dragLeaveEvent(self, event):
        self.clear_hover()
        self._drag_active = False
        if not self._dropping and self._opened_for_drag:
            # Same-surface geometry may briefly cause a toolkit drag leave and
            # re-enter. Preserve the surface for a bounded grace period only.
            self._leave_deadline.start(DRAG_LEAVE_GRACE_MS)

    def collapse_if_drag_left(self):
        if not self._drag_active and self._opened_for_drag:
            self.collapse()

    def dropEvent(self, event):
        self._leave_deadline.stop()
        self.clear_hover()
        self._drag_active = False
        if self._edge_state != "open" or not self.eligible(event):
            # No payload transfer unless compositor-confirmed full surface is
            # actually open and the user deliberately releases there.
            event.ignore()
            if self._opened_for_drag:
                self.collapse()
            return
        self._dropping = True
        try:
            super().dropEvent(event)
        finally:
            self._dropping = False
        if event.isAccepted():
            self._opened_for_drag = False  # keep selected files visible for explicit Run
        elif self._opened_for_drag:
            self.collapse()
