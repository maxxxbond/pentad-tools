"""Small Widgets counterparts of the Shell's sidebar controls. See docs/PANEL.md."""

from functools import lru_cache
from pathlib import Path
from .theme import ROLES
from .density import DEFAULT as DEFAULT_DENSITY

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetrics, QImage, QImageReader, QPainter,
    QPainterPath, QPen, QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget


ASSETS = Path(__file__).with_name("assets")
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


@lru_cache(maxsize=1)
def family():
    key = QFontDatabase.addApplicationFont(str(ASSETS / "Geist-Variable.ttf"))
    names = QFontDatabase.applicationFontFamilies(key)
    return names[0] if names else "sans-serif"


def font(size=14, weight=400):
    face = QFont(family())
    face.setPixelSize(size)
    face.setWeight(QFont.Weight(weight))
    return face


@lru_cache(maxsize=128)
def glyph(name, color, side):
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as p:
        QSvgRenderer(str(ASSETS / (name + ".svg"))).render(p)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(image.rect(), QColor(color))
    return image


def icon(p, name, color, x, y, side=20):
    pixels = round(side * p.device().devicePixelRatioF())
    p.drawImage(QRectF(x - side / 2, y - side / 2, side, side), glyph(name, color, pixels))


def fill(p, rect, color, radius):
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(rect), radius, radius)


def caption(p, rect, text, color, size=12, weight=400, align=CENTER):
    p.setFont(font(size, weight))
    p.setPen(QColor(color))
    p.drawText(rect, align, p.fontMetrics().elidedText(text, Qt.ElideRight, rect.width()))


class Button(QAbstractButton):
    """Native button semantics with the catalog row, quick tile and dial layouts."""

    step = Signal(int)

    def __init__(self, label, slot, kind="quiet", symbol="", detail=""):
        super().__init__()
        self.kind, self.symbol, self.detail = kind, symbol, detail
        self.highlighted = False
        self.setText(label)
        self.setAccessibleName(label)
        self.setAccessibleDescription(detail)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._density = None
        self.set_density(DEFAULT_DENSITY)
        if kind == "icon": self.setToolTip(label)
        self.clicked.connect(lambda: slot())

    def set_density(self,d):
        if d==self._density:return
        self._density=d
        kind=self.kind
        height=dict(row=d.row,landing=d.landing,tile=d.tile,mode=68,primary=d.button,
                    chip=d.chip,small=d.chip,segment=d.chip).get(kind,d.button)
        self.setFixedHeight(height)
        if kind=='icon': self.setFixedWidth(height)
        elif kind=='mode': self.setFixedWidth(76)
        elif kind=='small': self.setFixedWidth(QFontMetrics(font(12,500)).horizontalAdvance(self.text())+2*d.inner+6)
        self.update()

    def sizeHint(self):
        return QSize(60, self.height())

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def keyPressEvent(self, event):
        if self.kind in ("mode", "segment") and event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.step.emit(1 if event.key() == Qt.Key_Right else -1)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        c = self.window().colors
        r = self.rect()
        w, h = r.width(), r.height()
        kind = self.kind
        focus = self.hasFocus() and self.window().testAttribute(Qt.WA_KeyboardFocusChange)
        hot = self.underMouse() and self.isEnabled()
        selected = self.isChecked() or self.highlighted
        ink = c["text" if selected or hot or focus else "textStrong"]
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            if not self.isEnabled():
                p.setOpacity(.52)
            if kind == "primary":
                role = "accentTextPressed" if self.isDown() else "accentTextHover" if hot else "accent"
                fill(p, r, c[role], h / 2)
                caption(p, r, self.text(), c["onAccentText"], 14, 600)
            elif kind == "switch":
                self.paint_switch(p, c, r, ink, hot)
            elif kind == "mode":
                d = 44 if selected else 34
                fill(p, QRect((w-d)//2, (44-d)//2, d, d),
                     c["accent" if selected else "surfaceOverlay" if hot else "surfaceRaised"], d/2)
                icon(p, self.symbol, c["onAccentText" if selected else "textMuted"], w/2, 22)
                caption(p, QRect(0, 46, w, 20), self.text(),
                        ink if selected else c["textMuted"], 12, 600 if selected else 400)
            else:
                radius = dict(tile=14, landing=14, row=8, segment=14).get(kind, h/2)
                base = {"tile":"layerWash", "chip":"layerWash", "landing":"surfaceRaised",
                         "quiet":"surfaceRaised", "field":"surfaceRaised"}.get(kind)
                role = "surfaceOverlay" if selected or (focus and kind == "row") else base
                if role:
                    fill(p, r, c[role], radius)
                if self.isDown() or hot:
                    fill(p, r, c["layerPressed" if self.isDown() else "layerHover"], radius)
                if kind in ("row", "tile", "landing"):
                    pad=self._density.inner; text_x=pad+40
                    fill(p, QRect(pad, h//2-16, 32, 32), c["layerWell"], 6 if kind == "tile" else 8)
                    icon(p, self.symbol, ink, pad+16, h/2)
                    width = max(1,w-text_x-pad-(28 if kind == "landing" else 0))
                    if kind == "landing":
                        icon(p, "arrow-forward", c["textMuted"], w-pad-16, h/2, 16)
                    y = h//2 - (17 if self.detail else 10)
                    caption(p, QRect(text_x, y, width, 20), self.text(), ink, 14, 500, LEFT)
                    if self.detail:
                        caption(p, QRect(text_x, y+19, width, 16), self.detail, c["textMuted"], align=LEFT)
                elif kind == "field":
                    caption(p, r.adjusted(14, 0, -38, 0), self.text(), c["text"], 14, 400, LEFT)
                    p.save()
                    p.translate(w-20, h/2)
                    p.rotate(90)
                    icon(p, self.symbol, c["textMuted"], 0, 0, 16)
                    p.restore()
                elif kind == "icon":
                    icon(p, self.symbol, ink, w/2, h/2)
                elif kind == "chip" and selected:
                    tw = QFontMetrics(font(12)).horizontalAdvance(self.text())
                    icon(p, "check", c["accent"], (w-tw)/2-3, h/2, 14)
                    caption(p, r.adjusted(16, 0, 0, 0), self.text(), ink)
                else:
                    caption(p, r, self.text(), ink, 14 if kind == "quiet" else 12, 500)
            if focus:
                # The ring follows the shape it marks.
                corner = dict(tile=12, landing=12, row=6, mode=8).get(kind, h/2-2)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(c["onAccentText" if kind == "primary" else "accent"]), 2))
                p.drawRoundedRect(r.adjusted(2, 2, -2, -2), corner, corner)

    def paint_switch(self, p, c, r, ink, hot):
        on, h = self.isChecked(), r.height()
        caption(p, r.adjusted(0, 0, -52, 0), self.text(), ink, 14, 400, LEFT)
        track = QRect(r.width()-40, (h-24)//2, 40, 24)
        fill(p, track, c["accent" if on else "surfaceOverlay"], 12)
        if hot:
            fill(p, track, c["layerHover"], 12)
        knob = QRect(track.right()-20 if on else track.left()+3, track.top()+3, 18, 18)
        fill(p, knob, c["onAccentText" if on else "textMuted"], 9)


def thumbnail(path):
    # Read a bounded first raster frame only. Never hand a file URL to rich text or SVG.
    if not path or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}:
        return QImage()
    if not path.is_file() or path.stat().st_size > 32_000_000:
        return QImage()
    fmt = path.suffix[1:].lower().replace("jpg", "jpeg")
    reader = QImageReader(str(path), fmt.encode())
    reader.setAutoDetectImageFormat(False)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isEmpty() or max(size.width(), size.height()) > 16384 or size.width() * size.height() > 16_000_000:
        return QImage()
    if size.width() > 720 or size.height() > 400:
        reader.setScaledSize(size.scaled(720, 400, Qt.KeepAspectRatio))
    return reader.read()


class Stage(QWidget):
    """First input and proposed transformation, or the actual published result."""

    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.symbol = "input"
        self.outcome = self.turn = ""
        self.done = False
        self.setFixedHeight(196)

    def display(self, path, symbol, outcome, turn="", done=False):
        if path != getattr(self, "path", None) or done != self.done:
            self.path = path
            try:
                self.image = thumbnail(path)
            except OSError:
                self.image = QImage()
        self.symbol, self.outcome, self.turn, self.done = symbol, outcome, turn, done
        self.setAccessibleName(outcome)
        self.update()

    def paintEvent(self, event):
        c = self.window().colors
        w, h = self.width(), self.height()
        with QPainter(self) as p:
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(self.rect()), 14, 14)
            p.setClipPath(clip)
            fill(p, self.rect(), c["layerWell"], 14)
            if self.image.isNull():
                icon(p, self.symbol, c["textMuted"], w/2, h/2-16, 52)
            else:
                img = self.image
                p.setOpacity(.28)
                bg = img.size().scaled(self.size(), Qt.KeepAspectRatioByExpanding)
                p.drawImage(QRect((w-bg.width())//2, (h-bg.height())//2, bg.width(), bg.height()), img)
                p.setOpacity(1)
                if self.turn:
                    transform = QTransform()
                    if self.turn.startswith("flip"):
                        transform.scale(*((-1, 1) if self.turn == "flip-h" else (1, -1)))
                    else:
                        transform.rotate(int(self.turn))
                    img = img.transformed(transform)
                size = img.size().scaled(int(w*.62), h-68, Qt.KeepAspectRatio)
                x, y = (w-size.width())//2, (h-40-size.height())//2
                box = QRect(x, y, size.width(), size.height())
                fill(p, box.adjusted(-2, -2, 2, 2), c["success" if self.done else "accent"], 10)
                frame = QPainterPath()
                frame.addRoundedRect(QRectF(box), 8, 8)
                p.save()
                p.setClipPath(frame)
                fill(p, box, c["surfaceRaised"], 8)
                p.drawImage(box, img)
                p.restore()
            width = min(w-24, QFontMetrics(font(12, 500)).horizontalAdvance(self.outcome)+32)
            pill = QRect((w-width)//2, h-40, width, 28)
            fill(p, pill, c["surface"], 14)
            caption(p, pill.adjusted(8, 0, -8, 0), self.outcome,
                    c["success" if self.done else "text"], 12, 500)


def stylesheet(c,d=DEFAULT_DENSITY):
    return """
        QMainWindow#tools, QDialog#tools { background: %(surface)s; }
        QWidget { color: %(text)s; background: transparent; border: 0; }
        QWidget#track { background: %(surfaceRaised)s; border-radius: 17px; }
        QWidget#sheet { background: %(surfaceRaised)s; border-radius: 22px; }
        QLabel[role="caption"] { color: %(textMuted)s; }
        QLabel[role="error"] { color: %(error)s; }
        QLabel[role="success"] { color: %(success)s; }
        QLineEdit, QPlainTextEdit, QListWidget {
            selection-background-color: %(accent)s; selection-color: %(onAccentText)s;
            background: %(surfaceRaised)s; border-radius: 8px; border: 2px solid transparent;
        }
        QLineEdit#field { background: %(surfaceRaised)s; border-radius: 17px; padding: 0 10px; }
        QLineEdit#field:focus { border-color: %(accent)s; }
        QWidget#stage { background: %(layerWell)s; border-radius: 14px; }
        QPlainTextEdit { padding: %(inner)dpx; }
        QLineEdit { background: %(surfaceOverlay)s; padding: 0 %(searchPadding)dpx; placeholder-text-color: %(textMuted)s; }
        QLineEdit[keyboard="true"]:focus, QListWidget:focus, QPlainTextEdit:focus { border-color: %(accent)s; }
        QListWidget::item { height: %(listRow)dpx; border-radius: 6px; padding: 0 %(inner)dpx; }
        QListWidget::item:selected { background: %(layerSelected)s; color: %(text)s; }
        QListWidget::item:hover { background: %(layerHover)s; }
        QProgressBar { background: %(surfaceRaised)s; border-radius: 2px; }
        QProgressBar::chunk { background: %(accent)s; border-radius: 2px; }
        QScrollBar:vertical { width: 6px; background: transparent; }
        QScrollBar::handle:vertical { background: %(textFaint)s; min-height: 28px; border-radius: 3px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
        QToolTip { color: %(text)s; background: %(surfaceOverlay)s; padding: 6px; }
        QMenu { color: %(text)s; background: %(surfaceOverlay)s; padding: 6px; border-radius: 16px; }
        QMenu::separator { height: 8px; background: transparent; }
        QMenu::item { padding: 8px 18px; border-radius: 10px; }
        QMenu::item:selected { background: %(layerSelected)s; color: %(text)s; }
        QMenu::item:disabled { color: %(textMuted)s; background: transparent; }
        QMenu::indicator { width: 14px; height: 14px; }
    """ % {**c,"inner":d.inner,"searchPadding":d.inner+4,"listRow":d.list_row}
