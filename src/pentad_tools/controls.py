"""Option controls painted like the rest of the panel. Each one speaks plain values."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QPalette
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QMenu, QSizePolicy, QVBoxLayout, QWidget,
)
from .appearance import Button, font
from .density import DEFAULT as DEFAULT_DENSITY

# Wording of the options, in the order they are shown. Anything not listed keeps
# the catalog's own order and a plain upper-case name.
LABELS = {
    "image.resize.size": "Longest side", "image.resize.mode": "Resize to",
    "image.rotate.transform": "Turn", "image.barcode.qrOnly": "QR codes only",
    "image.ocr.language": "Language", "pdf.compress.level": "Quality", "pdf.split.every": "Every",
    "pdf.rotate.angle": "Turn", "pdf.rotate.pages": "Pages", "pdf.delete.pages": "Pages to delete",
    "pdf.images.dpi": "Resolution", "media.gif.fps": "Frame rate", "media.video.height": "Size",
    "media.vertical.fit": "Fit", "media.vertical.marks": "Caption",
    "media.vertical.title": "Words under the picture", "media.subtitles.words": "Words per line",
    "media.subtitles.burn": "Into the picture", "media.silence.padding": "Around words",
    "media.silence.subtitles": "Subtitles too", "archive.extract.password": "Password, if it has one",
    "checksum.expected": "Compare with", "start": "From", "end": "To",
    "width": "Width", "height": "Height",
}
QUALITY = {"screen": "Small", "ebook": "Balanced", "printer": "High"}
SPEECH = {
    "auto": "Detect", "en": "English", "uk": "Ukrainian", "de": "German", "fr": "French",
    "es": "Spanish", "it": "Italian", "pl": "Polish", "pt": "Portuguese", "nl": "Dutch",
    "cs": "Czech", "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "tr": "Turkish", "sv": "Swedish",
}
TEXTS = {
    "image.compress.quality": {"60": "Small", "75": "Balanced", "85": "High"},
    "image.resize.size": {k: k for k in ("640", "1280", "1920", "2560", "3840", "50%")},
    "image.resize.mode": {"side": "One side", "fit": "Fit inside", "fill": "Fill and crop"},
    "pdf.compress.level": QUALITY,
    "pdf.split.every": {"1": "Page", "2": "2 pages", "5": "5 pages", "10": "10 pages"},
    "pdf.rotate.angle": {"90": "Right", "180": "Upside down", "270": "Left"},
    "pdf.images.dpi": {"72": "72 dpi", "150": "150 dpi", "300": "300 dpi"},
    "media.gif.width": {"320": "320", "480": "480", "640": "640", "800": "800"},
    "media.gif.fps": {"10": "10 fps", "15": "15 fps", "24": "24 fps"},
    "media.video.quality": {"small": "Small", "balanced": "Balanced", "high": "High"},
    "media.video.height": {"keep": "Original", "1080": "1080p", "720": "720p", "480": "480p"},
    "media.fit.size": {"8": "8 MB", "10": "10 MB", "25": "25 MB", "50": "50 MB"},
    "media.vertical.fit": {"crop": "Crop the middle", "blur": "Whole, blurred behind"},
    "media.subtitles.language": SPEECH, "media.silence.language": SPEECH,
    "media.subtitles.format": {"srt": "SRT", "vtt": "WebVTT"},
    "media.silence.padding": {"small": "Tight", "normal": "Normal", "loose": "Loose"},
    "archive.create.format": {"zip": "ZIP", "7z": "7z", "tar.zst": "tar.zst"},
}
COMMON = {
    "webp": "WebP", "90": "Right", "270": "Left", "180": "180°", "flip-h": "Mirror", "flip-v": "Flip",
    "sha256": "SHA-256", "sha512": "SHA-512", "blake2b": "BLAKE2b", "sha1": "SHA-1", "opus": "Opus",
}
HINTS = {
    "pages": "1-3, 5, 8-", "language": "eng+deu", "hash": "Expected checksum, optional",
    "pixels": "Pixels", "caption": "Optional",
}


def option_text(value, key=""):
    return TEXTS.get(key, {}).get(value) or COMMON.get(value) or value.upper()


def option_label(spec, field):
    if "/" in spec.id:
        return field.label
    return LABELS.get(f"{spec.id}.{field.id}") or LABELS.get(field.id) or field.label or field.id.capitalize()


def choices_for(spec, field):
    if field.texts:
        return list(field.texts)
    key = f"{spec.id}.{field.id}"
    known = [value for value in TEXTS.get(key, {}) if value in field.choices]
    return [(value, option_text(value, key))
            for value in (*known, *(v for v in field.choices if v not in known))]


def popup(anchor, name, sections):
    """The panel's one menu: exclusive choices, in titled sections when there are several."""
    window = anchor.window()
    menu = QMenu(anchor)
    menu.setAccessibleName(name)
    menu.setFont(font())
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    palette = menu.palette()
    for role, token in ((QPalette.WindowText, "text"), (QPalette.Text, "text"),
                        (QPalette.Window, "surfaceOverlay"), (QPalette.Base, "surfaceOverlay"),
                        (QPalette.Highlight, "surfaceOverlay"), (QPalette.HighlightedText, "text")):
        palette.setColor(role, QColor(window.colors[token]))
    menu.setPalette(palette)
    for title, items, current, chosen in sections:
        if title:
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(title).setEnabled(False)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for value, text in items:
            action = menu.addAction(text)
            action.setCheckable(True)
            group.addAction(action)
            action.setChecked(value == current)
            action.triggered.connect(lambda _checked, v=value, use=chosen: use(v))
    menu.aboutToHide.connect(menu.deleteLater)
    size = menu.sizeHint()
    # Above the control, and not past the right edge of the window it belongs to.
    menu.popup(anchor.mapToGlobal(QPoint(min(0, anchor.width() - size.width()), -size.height() - 4)))
    return menu


class Segments(QWidget):
    """One choice out of a few, all of them in sight."""

    currentTextChanged = Signal(str)

    def __init__(self, items, name):
        super().__init__()
        self.setObjectName("track")
        self.setAttribute(Qt.WA_StyledBackground)
        self.values = [value for value, _ in items]
        self.value = self.values[0]
        self.buttons = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(0)
        for index, (_, text) in enumerate(items):
            button = Button(text, lambda i=index: self.pick(i), "segment")
            button.setAccessibleName(f"{name} {text}")
            button.setCheckable(True)
            button.step.connect(lambda delta, i=index: self.move(i + delta))
            self.buttons.append(button)
            layout.addWidget(button, button.fontMetrics().horizontalAdvance(text) + 24)
        self.setAccessibleName(name)
        self.set_density(DEFAULT_DENSITY)
        self.show_value()

    def set_density(self, d):
        self.setFixedHeight(d.chip + 6)
        for button in self.buttons:
            button.set_density(d)

    def show_value(self):
        for value, button in zip(self.values, self.buttons):
            button.setChecked(value == self.value)

    def currentText(self):
        return self.value

    def setCurrentText(self, value):
        if value in self.values and value != self.value:
            self.value = value
            self.show_value()
            self.currentTextChanged.emit(value)
        else:
            self.show_value()

    def pick(self, index):
        self.setCurrentText(self.values[index])

    def move(self, index):
        if 0 <= index < len(self.buttons):
            self.buttons[index].setFocus(Qt.TabFocusReason)
            self.buttons[index].click()


class TextField(QLineEdit):
    def __init__(self, value="", hint=""):
        super().__init__(value)
        self.setObjectName("field")
        self.setPlaceholderText(hint)
        self.setFont(font())
        self.setAcceptDrops(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_density(DEFAULT_DENSITY)

    def set_density(self, d):
        self.setFixedHeight(d.button)


def password_edit(value=""):
    widget = TextField(value)
    # Qt counts UTF-16 code units; the validator applies the actual
    # character/UTF-8 length limits instead of silently cutting a valid value.
    widget.setMaxLength(1024)
    widget.setEchoMode(QLineEdit.EchoMode.Password)
    widget.setInputMethodHints(Qt.InputMethodHint.ImhHiddenText
                               | Qt.InputMethodHint.ImhSensitiveData
                               | Qt.InputMethodHint.ImhNoPredictiveText)
    return widget


class SizeChoice(QWidget):
    """The usual sizes, and one of your own next to them."""

    currentTextChanged = Signal(str)

    def __init__(self, items, name):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.segments = Segments(items, name)
        self.edit = TextField(hint="Or your own, in pixels")
        self.edit.setMaxLength(5)
        self.edit.setAccessibleName(name + " of your own, in pixels")
        layout.addWidget(self.segments)
        layout.addWidget(self.edit)
        self.buttons = self.segments.buttons
        for button, value in zip(self.buttons, self.segments.values):
            button.clicked.connect(lambda _checked=False, v=value: self.setCurrentText(v))
        self.edit.textChanged.connect(self.typed)

    def set_density(self, d):
        self.segments.set_density(d)
        self.edit.set_density(d)

    def typed(self, text):
        for button, value in zip(self.buttons, self.segments.values):
            button.setChecked(not text and value == self.segments.value)
        self.currentTextChanged.emit(self.currentText())

    def currentText(self):
        return self.edit.text() or self.segments.value

    def setCurrentText(self, value):
        if value in self.segments.values:
            before = self.currentText()
            blocked = self.edit.blockSignals(True)
            self.edit.clear()
            self.edit.blockSignals(blocked)
            self.segments.setCurrentText(value)
            self.segments.show_value()
            if before != value:
                self.currentTextChanged.emit(value)
        else:
            self.edit.setText(value)

    setEditText = setCurrentText


class MenuChoice(Button):
    """One choice out of many: the current one, and a menu with the rest."""

    currentTextChanged = Signal(str)

    def __init__(self, items, name):
        self.items, self.name, self.value = items, name, items[0][0]
        super().__init__(items[0][1], self.open, "field", "chevron-right")
        self.setCurrentText(self.value)

    def open(self):
        popup(self, self.name, [("", self.items, self.value, self.setCurrentText)])

    def currentText(self):
        return self.value

    def setCurrentText(self, value):
        texts = dict(self.items)
        if value not in texts:
            return
        changed = value != self.value
        self.value = value
        self.setText(texts[value])
        self.setAccessibleName(f"{self.name} {texts[value]}")
        self.update()
        if changed:
            self.currentTextChanged.emit(value)


class Switch(Button):
    """A yes or no, kept in the words the catalog uses for it."""

    currentTextChanged = Signal(str)

    def __init__(self, text, off, on, value):
        super().__init__(text, lambda: None, "switch")
        self.off, self.on = off, on
        self.setCheckable(True)
        self.setChecked(value == on)
        self.toggled.connect(lambda _on: self.currentTextChanged.emit(str(self.currentText())))

    def currentText(self):
        return self.on if self.isChecked() else self.off

    def setCurrentText(self, value):
        self.setChecked(value == self.on)


def control_for(spec, field):
    """Return the control for one catalog field and whether it needs a caption above."""
    name = option_label(spec, field)
    if field.kind == "boolean":
        return Switch(name, False, True, field.default), False
    if field.kind == "choice" and set(field.choices) in ({"on", "off"}, {"yes", "no"}):
        off, on = ("off", "on") if "on" in field.choices else ("no", "yes")
        return Switch(name, off, on, field.default), False
    if field.kind in ("choice", "size"):
        items = choices_for(spec, field)
        widget = (SizeChoice if field.kind == "size" else MenuChoice if len(items) > 6 else Segments)(items, name)
        widget.setCurrentText(field.default)
        return widget, True
    if field.kind == "secret":
        widget = password_edit(field.default)
    else:
        hint = field.hint or {"start": "0:00", "end": "End"}.get(field.id) or HINTS.get(field.kind, "")
        if field.kind == "pages" and not field.required:
            hint = "All pages"
        widget = TextField(field.default, hint)
        widget.setMaxLength({"pages": 1000, "text": 2000}.get(field.kind, 200))
    widget.setAccessibleName(name)
    return widget, True


class Form(QWidget):
    """The options of one action. Short text fields that follow each other share a row."""

    changed = Signal()

    def __init__(self):
        super().__init__()
        self.density = DEFAULT_DENSITY
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(12)
        self.controls, self.cells, self.rows = {}, {}, []
        self.confirmation = None

    def cell(self, widget, name):
        cell = QWidget()
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        if name:
            caption = QLabel(name)
            caption.setTextFormat(Qt.PlainText)
            caption.setFont(font(12, 500))
            caption.setProperty("role", "caption")
            caption.setBuddy(widget)
            layout.addWidget(caption)
        layout.addWidget(widget)
        return cell

    def build(self, spec):
        for row, _ in self.rows:
            self.column.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.controls, self.cells, self.rows = {}, {}, []
        self.confirmation = None
        pair = None
        # What decides which fields follow comes first, so nothing moves above it.
        leads = {other.when[0] for other in spec.fields if other.when}
        for field in sorted(spec.fields, key=lambda f: f.id not in leads or spec.option == f.id):
            widget, captioned = control_for(spec, field)
            signal = widget.textChanged if isinstance(widget, QLineEdit) else widget.currentTextChanged
            signal.connect(lambda *_: self.changed.emit())
            widget.set_density(self.density)
            cell = self.cell(widget, option_label(spec, field) if captioned else "")
            self.controls[field.id], self.cells[field.id] = widget, cell
            if field.kind in ("time", "pixels") and pair is not None:
                pair[0].layout().addWidget(cell, 1)
                pair[1].append(field)
                pair = None
                continue
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            line.addWidget(cell, 1)
            self.rows.append((row, [field]))
            self.column.addWidget(row)
            pair = self.rows[-1] if field.kind in ("time", "pixels") else None
        if spec.id == "pdf.lock":
            # Confirmation is a form-only safety check. The runner receives
            # one user password and never receives or stores the confirmation.
            self.confirmation = password_edit()
            self.confirmation.set_density(self.density)
            self.confirmation.setAccessibleName("Confirm new password")
            self.confirmation.textChanged.connect(lambda *_: self.changed.emit())
            row = self.cell(self.confirmation, "Confirm new password")
            self.rows.append((row, []))
            self.column.addWidget(row)
        self.show_active()

    def values(self):
        return {name: widget.text() if isinstance(widget, QLineEdit) else widget.currentText()
                for name, widget in self.controls.items()}

    def show_active(self):
        values = self.values()
        for row, fields in self.rows:
            for field in fields:
                self.cells[field.id].setVisible(field.active(values))
            row.setVisible(not fields or any(field.active(values) for field in fields))
        self.setVisible(bool(self.rows))

    def set_density(self, d):
        self.density = d
        self.column.setSpacing(d.section_gap)
        for widget in (*self.controls.values(), *([self.confirmation] if self.confirmation else [])):
            widget.set_density(d)

    def clear_secrets(self):
        """Empty the password fields without waking the form or the result."""
        for widget in (*self.controls.values(), self.confirmation):
            if isinstance(widget, QLineEdit) and widget.echoMode() == QLineEdit.EchoMode.Password:
                blocked = widget.blockSignals(True)
                widget.clear()
                widget.blockSignals(blocked)
