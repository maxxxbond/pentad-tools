"""The side panel: the same Tools, on a surface that slides out of the left edge."""

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRect, QRectF, QSocketNotifier, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from . import instance, surface

WIDTH, SHADOW, RADIUS, SLIDE = 390, 32, 32, 260


class Overlay(QWidget):
    """A see-through strip that holds the panel, its shadow and its motion."""

    def __init__(self, panel, kind, slide=SLIDE):
        super().__init__()
        self.panel, self.kind = panel, kind
        self.hidden = self.leaving = self.held = False
        self.server = self.notifier = None
        self.setWindowTitle("Pentad Tools")
        self.setAttribute(Qt.WA_TranslucentBackground)
        flags = Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        if kind == "x11":
            # A utility window floats in tiling managers and stays off the taskbar.
            flags |= Qt.Tool | Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_QuitOnClose)
        panel.setParent(self, Qt.Widget)
        panel.embed(self)
        panel.finished.connect(lambda _reply: self.come_back())
        self.shown = 0.0
        self.waiting = True
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(slide)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.slide)
        self.motion.finished.connect(self.arrived)
        self.resize(WIDTH + SHADOW, self.place().height())

    # The controls paint with the colors of the window they stand in.
    @property
    def colors(self):
        return self.panel.colors

    @property
    def density(self):
        return self.panel.density

    def place(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def open(self):
        """Show the surface. False if the desktop refuses the overlay role."""
        if self.kind == "layer":
            self.winId()
            if not surface.attach(self.windowHandle()):
                return False
        elif self.kind == "x11":
            area = self.place()
            self.setGeometry(area.left(), area.top(), WIDTH + SHADOW, area.height())
        self.hidden = self.held = False
        self.waiting = True
        self.show()
        self.activateWindow()
        if self.panel.operation == "" and self.panel.code is None:
            self.panel.catalog.search.setFocus()
        return True

    def slide(self, value):
        self.shown = float(value)
        self.panel.move(round((self.shown - 1) * WIDTH), 0)
        self.update()

    def go(self, target):
        self.motion.stop()
        self.motion.setStartValue(self.shown)
        self.motion.setEndValue(float(target))
        self.motion.start()

    def arrived(self):
        if not self.leaving:
            self.claim()
            return
        self.leaving = False
        if self.panel.job:
            # The job goes on out of sight, and its result brings the panel back.
            self.hidden = True
            self.hide()
        else:
            self.close()

    def claim(self):
        # Hyprland and KWin focus a new panel. Sway waits for a click, so insist
        # there until the pointer or a dialog goes elsewhere.
        if self.kind == "layer" and not self.isActiveWindow():
            self.hold(True)
        else:
            self.activateWindow()

    def hold(self, held):
        if self.held != held and self.windowHandle() is not None:
            self.held = held
            surface.hold_keyboard(self.windowHandle(), held)
            self.update()  # The change takes effect with the next frame.

    def event(self, event):
        if event.type() == QEvent.WindowBlocked or (
                event.type() == QEvent.Leave and not QApplication.activePopupWidget()):
            self.hold(False)
        return super().event(event)

    def leave(self):
        if not self.leaving and not self.hidden:
            self.leaving = True
            self.go(0)

    def come_back(self):
        if self.panel.closing:
            return
        if self.hidden:
            self.open()
        elif self.leaving:
            self.leaving = False
            self.go(1)

    def toggle(self):
        self.come_back() if self.hidden or self.leaving else self.leave()

    def listen(self):
        self.server = instance.listen()
        if self.server is not None:
            self.notifier = QSocketNotifier(self.server.fileno(), QSocketNotifier.Read, self)
            self.notifier.activated.connect(lambda *_: self.asked())

    def asked(self):
        files = instance.receive(self.server)
        if files is None:
            return
        if files:
            self.panel.add_files(files)
            self.come_back()
            self.claim()
        else:
            self.toggle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.panel.resize(WIDTH, self.height())
        self.panel.move(round((self.shown - 1) * WIDTH), 0)

    def showEvent(self, event):
        super().showEvent(event)
        if self.kind == "layer" and self.windowHandle() is not None:
            # Clicks beside the panel belong to the windows under the shadow.
            self.windowHandle().setMask(QRegion(QRect(0, 0, WIDTH, 1 << 15)))

    def paintEvent(self, _event):
        if self.waiting:
            # Start once the surface is on screen, or the first frames are lost.
            self.waiting = False
            QTimer.singleShot(0, lambda: self.go(1))
        left = (self.shown - 1) * WIDTH
        h = self.height()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            dark = self.panel.dark
            steps = 12
            for i in range(steps, 0, -1):
                # Layers that add up to one soft shadow on the free side.
                grow = 1.5 * i
                p.setBrush(QColor(0, 0, 0, 7 if dark else 4))
                p.drawRoundedRect(QRectF(left - RADIUS, 4 - grow, WIDTH + RADIUS + grow, h - 2 + 2 * grow),
                                  RADIUS + grow, RADIUS + grow)
            p.setBrush(QColor(self.colors["surface"]))
            p.drawPath(self.shape(left, h))

    @staticmethod
    def shape(left, h):
        path = QPainterPath(QPointF(left, 0))
        right = left + WIDTH
        path.lineTo(right - RADIUS, 0)
        path.arcTo(QRectF(right - 2*RADIUS, 0, 2*RADIUS, 2*RADIUS), 90, -90)
        path.lineTo(right, h - RADIUS)
        path.arcTo(QRectF(right - 2*RADIUS, h - 2*RADIUS, 2*RADIUS, 2*RADIUS), 0, -90)
        path.lineTo(left, h)
        path.closeSubpath()
        return path

    def closeEvent(self, event):
        # The panel cancels its job first; then it asks to close again.
        if not self.panel.close():
            event.ignore()
            self.panel.finished.connect(lambda _reply: self.close(), Qt.SingleShotConnection)
            return
        if self.server is not None:
            self.notifier.setEnabled(False)
            instance.close(self.server)
            self.server = None
        super().closeEvent(event)
        QApplication.instance().quit()
