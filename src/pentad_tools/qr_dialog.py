"""Independent, accessible QR editor backed by the same isolated local renderer."""

import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QProcess, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QGridLayout, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget,
)

from .appearance import Button, font, icon, stylesheet
from .cli import qr_argv
from .controls import Segments, TextField
from .density import DEFAULT as DEFAULT_DENSITY
from .panel import box, label, scroll
from .qr_catalog import theme_catalog
from .system_appearance import SystemAppearance

MAX_REPLY = 1_500_000


INKS = (("foreground", "Code"), ("background", "Background"), ("gradient", "Gradient to"),
        ("eyeOuter", "Corner ring"), ("eyeCenter", "Corner center"))
FORMATS = {"png": ("PNG", 8), "png2": ("PNG", 16), "svg": ("SVG", 8)}


class Preview(QWidget):
    """The stage the code stands on. Empty, it shows the symbol of the tool."""

    def __init__(self):
        super().__init__()
        self.setObjectName("stage")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(240)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        self.code = QSvgWidget()
        self.code.setAccessibleName("Generated QR code preview")
        self.code.setFixedSize(208, 208)
        layout.addWidget(self.code, 0, Qt.AlignmentFlag.AlignCenter)
        self.code.hide()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.code.isHidden():
            with QPainter(self) as p:
                icon(p, "qr-code-2", self.window().colors["textMuted"], self.width()/2, self.height()/2, 52)


class Ink(TextField):
    """A color written as RRGGBB, with the color itself beside it."""

    def __init__(self):
        super().__init__(hint="RRGGBB")
        self.setMaxLength(7)
        self.setTextMargins(22, 0, 0, 0)

    def paintEvent(self, event):
        super().paintEvent(event)
        color = QColor("#" + self.text().removeprefix("#"))
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor(self.window().colors["textMuted"]))
            p.setBrush(color if color.isValid() else Qt.BrushStyle.NoBrush)
            p.drawEllipse(12, (self.height()-16)//2, 16, 16)


class QrDialog(QDialog):
    closed = Signal()

    def __init__(self, parent=None, embedded=False):
        super().__init__(parent)
        if embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
        self.setWindowTitle("Create QR code")
        self.resize(390, 680)
        self.setMinimumSize(310, 340)
        self.setObjectName("tools")
        self.setFont(font())
        self.density = DEFAULT_DENSITY
        # Follow the window that opened this one, or the system on its own.
        self.own_appearance = not hasattr(parent, "appearance")
        self.appearance = SystemAppearance(parent=self) if self.own_appearance else parent.appearance
        self.colors = self.appearance.current.roles
        self.revision = 0
        self.matrix = None
        self.matrix_text = None
        self.rendered = None
        self.job = None
        self.closing = False
        self.overflow = False
        self.output = bytearray()
        self.last_text = ""
        self.timer = QTimer(self, singleShot=True, interval=300)
        self.timer.timeout.connect(self.render)
        self.deadline = QTimer(self, singleShot=True, interval=15000)
        self.deadline.timeout.connect(self.stop)
        self.escalate = QTimer(self, singleShot=True, interval=5500)
        self.escalate.timeout.connect(self.force_stop)
        self.themes = theme_catalog()
        outer = box(self)
        outer.setContentsMargins(16, 16, 16, 16)
        if embedded:
            outer.setContentsMargins(12, 12, 12, 12)
            head = box(gap=8, horizontal=True)
            head.addWidget(Button("Back to tools", self.close, "icon", "arrow-back"))
            head.addWidget(label("QR code", "heading"), 1)
            head.addWidget(Button("Close", parent.overlay.leave, "icon", "close"))
            outer.addLayout(head)
        area, layout = scroll()
        layout.setSpacing(12)
        outer.addWidget(area, 1)
        self.source = QPlainTextEdit()
        self.source.setAccessibleName("Text or URL for QR code")
        self.source.setPlaceholderText("Text or URL")
        self.source.setFont(font())
        self.source.setTabChangesFocus(True)
        self.source.setFixedHeight(76)
        layout.addWidget(self.source)
        self.stage = Preview()
        self.preview = self.stage.code
        layout.addWidget(self.stage)
        self.theme = self.choice(layout, "Design", [(theme["id"], theme["label"]) for theme in self.themes] + [("custom", "Custom")])
        self.custom = Button("Change the style", lambda: None, "quiet")
        self.custom.setCheckable(True)
        layout.addWidget(self.custom)
        self.advanced = QWidget()
        advanced = box(self.advanced, 12)
        layout.addWidget(self.advanced)
        self.advanced.hide()
        self.custom.toggled.connect(self.advanced.setVisible)
        self.shape = self.choice(advanced, "Dots", [("square", "Square"), ("rounded", "Rounded"), ("dots", "Round")])
        self.frame = self.choice(advanced, "Frame", [("none", "None"), ("outline", "Outline"), ("corners", "Corners")])
        self.eye = self.choice(advanced, "Corners", [("square", "Square"), ("rounded", "Rounded"), ("ring", "Ring"), ("duotone", "Two-tone")])
        self.inks = {}
        colors = QGridLayout()
        colors.setHorizontalSpacing(8)
        colors.setVerticalSpacing(12)
        advanced.addLayout(colors)
        for index, (key, name) in enumerate(INKS):
            field = Ink()
            field.setAccessibleName(name + " color, RGB hex")
            self.inks[key] = field
            cell = box(gap=4)
            cell.addWidget(label(name))
            cell.addWidget(field)
            colors.addLayout(cell, index//2, index % 2)
        layout.addStretch(1)
        self.status = label("Enter text to create a QR code.")
        outer.addWidget(self.status)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        outer.addLayout(controls)
        self.format = Segments([("png", "PNG"), ("png2", "PNG 2×"), ("svg", "SVG")], "Export format and size")
        controls.addWidget(self.format, 3)
        self.cancel = Button("Cancel", self.stop, "quiet")
        self.cancel.setEnabled(False)
        self.cancel.hide()
        controls.addWidget(self.cancel, 2)
        self.save = Button("Save…", self.choose_output, "primary")
        self.save.setEnabled(False)
        controls.addWidget(self.save, 2)
        # A preview takes a moment; only a job that drags on offers to stop.
        self.slow = QTimer(self, singleShot=True, interval=1000)
        self.slow.timeout.connect(lambda: self.waiting(True))
        self.apply_density(self.appearance.density)
        self.apply_theme(self.appearance.current)
        self.appearance.changed.connect(self.apply_theme)
        self.appearance.densityChanged.connect(self.apply_density)
        QShortcut(QKeySequence.StandardKey.Save, self, activated=self.choose_output)
        self.set_theme(self.theme.currentText())
        self.source.setFocus(Qt.FocusReason.OtherFocusReason)
        self.theme.currentTextChanged.connect(self.set_theme)
        self.source.textChanged.connect(self.changed)
        for combo in (self.shape, self.frame, self.eye):
            combo.currentTextChanged.connect(self.customized)
        for field in self.inks.values():
            field.textEdited.connect(self.customized)

    def choice(self, layout, name, items):
        segments = Segments(items, name)
        cell = box(gap=4)
        cell.addWidget(label(name))
        cell.addWidget(segments)
        layout.addLayout(cell)
        return segments

    def apply_density(self, d):
        self.density = d
        for widget in (*self.findChildren(Button), *self.findChildren(Segments), *self.findChildren(TextField)):
            widget.set_density(d)
        self.format.setFixedHeight(d.button)

    def apply_theme(self, state):
        self.colors = state.roles
        self.setStyleSheet(stylesheet(self.colors) + (
            "" if self.isWindow() else "QDialog#tools { background: transparent; }"))
        self.update()

    def waiting(self, shown):
        self.slow.stop()
        self.cancel.setVisible(shown)
        self.save.setVisible(not shown)

    def set_theme(self, name):
        theme = next((theme for theme in self.themes if theme["id"] == name), None)
        if theme:
            for key, segments in (("shape", self.shape), ("frame", self.frame), ("eye", self.eye)):
                before = segments.blockSignals(True)
                segments.setCurrentText(theme[key])
                segments.blockSignals(before)
            for key, field in self.inks.items():
                field.setText(theme.get(key, ""))
        self.changed()

    def customized(self, *_):
        before = self.theme.blockSignals(True)
        self.theme.setCurrentText("custom")
        self.theme.blockSignals(before)
        self.changed()

    def style(self):
        return dict(shape=self.shape.currentText(), frame=self.frame.currentText(), eye=self.eye.currentText(), **{key: field.text().removeprefix("#").upper() for key, field in self.inks.items()})

    def changed(self, *_):
        text = self.source.toPlainText()
        if text != self.last_text:
            self.matrix = None
            self.matrix_text = None
            self.last_text = text
        self.revision += 1
        self.rendered = None
        self.preview.hide()
        self.save.setEnabled(False)
        if not text.strip():
            self.timer.stop()
            self.status.setText("Enter text to create a QR code.")
        elif len(text.encode("utf-8")) > 4096:
            self.timer.stop()
            self.status.setText("QR input is limited to 4 KiB.")
        else:
            self.status.setText("Preparing preview…")
            self.timer.start()

    def render(self):
        text = self.source.toPlainText()
        if self.job or not text.strip() or len(text.encode("utf-8")) > 4096:
            return
        payload = dict(operation="preview", **self.style())
        if self.matrix is not None and self.matrix_text == text:
            payload["matrix"] = self.matrix
        else:
            payload["text"] = text
        self.start(payload, text)

    def start(self, payload, text):
        proc = QProcess(self)
        self.job = (proc, payload, self.revision, text)
        self.output.clear()
        self.overflow = False
        self.cancel.setEnabled(True)
        self.slow.start()
        self.save.setEnabled(False)
        data = json.dumps(payload, ensure_ascii=True).encode("ascii")
        proc.started.connect(lambda: (proc.write(data), proc.closeWriteChannel()))
        proc.readyReadStandardOutput.connect(self.read_output)
        proc.readyReadStandardError.connect(lambda: proc.readAllStandardError())
        proc.finished.connect(self.on_process_finished)
        proc.errorOccurred.connect(lambda error: self.failed_start(error))
        argv = qr_argv()
        proc.setProgram(argv[0])
        proc.setArguments(argv[1:])
        self.deadline.start()
        proc.start()

    def read_output(self):
        if not self.job:
            return
        chunk = bytes(self.job[0].readAllStandardOutput())
        if len(self.output) + len(chunk) > MAX_REPLY:
            self.overflow = True
            self.stop()
        elif not self.overflow:
            self.output.extend(chunk)

    def failed_start(self, error):
        if self.job and error == QProcess.ProcessError.FailedToStart:
            self.complete(None, "Could not start the local QR renderer.")

    def on_process_finished(self, code, _status):
        if not self.job:
            return
        self.read_output()
        try:
            result = json.loads(self.output) if not self.overflow else None
        except (ValueError, UnicodeError, RecursionError):
            result = None
        if code == 0 and isinstance(result, dict) and result.get("ok") is True:
            self.complete(result, "")
        else:
            reason = result.get("reason") if isinstance(result, dict) else None
            messages = {"unavailable": "Install qrencode to generate a QR code.",
                        "invalid": "Check the text and dark-on-light RGB colors."}
            self.complete(None, messages.get(reason, "QR rendering failed or was cancelled."))

    def complete(self, result, error):
        proc, payload, revision, text = self.job
        self.job = None
        self.deadline.stop()
        self.escalate.stop()
        self.cancel.setEnabled(False)
        self.waiting(False)
        proc.deleteLater()
        if self.closing:
            self.close()
            return
        if payload["operation"] == "preview" and result and text == self.source.toPlainText():
            matrix = result.get("matrix")
            n = len(matrix) if isinstance(matrix, list) else 0
            if 21 <= n <= 177 and (n - 21) % 4 == 0 and all(isinstance(row, str) and len(row) == n and not (set(row) - {"0", "1"}) for row in matrix):
                self.matrix, self.matrix_text = matrix, text
                if revision == self.revision and isinstance(result.get("svg"), str):
                    self.preview.load(QByteArray(result["svg"].encode("utf-8")))
                    self.preview.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
                    if self.preview.renderer().isValid():
                        self.rendered = (matrix, self.style(), revision)
                        self.preview.show()
                        self.status.setText("Ready to save as PNG or SVG.")
            if revision == self.revision and not self.rendered:
                self.status.setText("Invalid QR renderer response.")
        elif revision == self.revision:
            self.status.setText(error or "QR image saved.")
        self.save.setEnabled(bool(self.rendered and self.rendered[2] == self.revision))
        # changed() owns the debounce timer. If it is still active, leave
        # its original deadline alone. If it expired while this job was
        # busy, render the latest valid revision now (never replay a save).
        if revision != self.revision and not self.timer.isActive():
            self.render()

    def choose_output(self):
        if not self.rendered or self.job:
            return
        fmt, scale = FORMATS[self.format.currentText()]
        rev = self.revision
        filename, _ = QFileDialog.getSaveFileName(self, "Save QR code", "qr-code." + fmt.lower(), f"{fmt} image (*.{fmt.lower()})")
        if filename and self.revision == rev:
            path = Path(filename)
            if not path.suffix:
                path = path.with_suffix("." + fmt.lower())
            self.export_to(path, fmt, scale)

    def export_to(self, path, fmt, scale):
        if self.job or not self.rendered or self.rendered[2] != self.revision:
            return False
        if not path.is_absolute() or path.suffix.lower() != "." + fmt.lower():
            self.status.setText("Choose a matching local PNG or SVG file.")
            return False
        matrix, style, _ = self.rendered
        self.start(dict(operation="save", output=str(path), format=fmt, scale=scale, matrix=matrix, **style), self.source.toPlainText())
        return True

    def stop(self):
        if self.job:
            self.job[0].terminate()
            self.escalate.start()

    def force_stop(self):
        if self.job:
            self.job[0].kill()

    def closeEvent(self, event):
        self.timer.stop()
        if self.job:
            self.closing = True
            self.stop()
            event.ignore()
        else:
            if self.own_appearance:
                self.appearance.close()
            event.accept()
            self.closed.emit()

    def reject(self):
        self.close()
