"""Independent, accessible QR editor backed by the same isolated local renderer."""

import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QProcess, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .cli import qr_argv
from .qr_catalog import theme_catalog

MAX_REPLY = 1_500_000


class QrDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create QR code")
        self.resize(540, 690)
        self.setMinimumSize(310, 340)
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
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        page = QWidget()
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.addLayout(form)
        self.source = QPlainTextEdit()
        self.source.setAccessibleName("Text or URL for QR code")
        self.source.setPlaceholderText("Text or URL")
        self.source.setMaximumHeight(96)
        form.addRow("&Text", self.source)
        self.theme = QComboBox()
        self.theme.setAccessibleName("Design theme")
        for theme in self.themes:
            self.theme.addItem(theme["label"], theme["id"])
        self.theme.addItem("Custom", "custom")
        form.addRow("&Theme", self.theme)
        self.custom = QPushButton("Customize style…")
        self.custom.setCheckable(True)
        layout.addWidget(self.custom)
        self.advanced = QWidget()
        advanced_form = QFormLayout(self.advanced)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        advanced_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.addWidget(self.advanced)
        self.advanced.hide()
        self.custom.toggled.connect(self.advanced.setVisible)
        self.shape = self.combo(advanced_form, "Module &shape", "Module shape", [("Square", "square"), ("Rounded", "rounded"), ("Dots", "dots")])
        self.frame = self.combo(advanced_form, "&Frame", "Decorative frame", [("None", "none"), ("Outline", "outline"), ("Corners", "corners")])
        self.eye = self.combo(advanced_form, "&Eyes", "Finder eyes", [("Square", "square"), ("Rounded", "rounded"), ("Ring", "ring"), ("Two-tone", "duotone")])
        self.inks = {}
        for key, label in (("foreground", "Foreground"), ("background", "Background"), ("gradient", "Gradient end (optional)"), ("eyeOuter", "Outer eye (optional)"), ("eyeCenter", "Center eye (optional)")):
            field = QLineEdit()
            field.setAccessibleName(label + " RGB hex")
            field.setPlaceholderText("RRGGBB")
            field.setMaxLength(7)
            self.inks[key] = field
            advanced_form.addRow(label, field)
        self.preview = QSvgWidget()
        self.preview.setAccessibleName("Generated QR code preview")
        self.preview.setMinimumSize(180, 180)
        self.preview.setMaximumSize(320, 320)
        layout.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.preview.hide()
        self.status = QLabel("Enter text to create a QR code.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        controls = QHBoxLayout()
        outer.addLayout(controls)
        self.format = QComboBox()
        self.format.setAccessibleName("Export format and size")
        for label, item in (("PNG", ("PNG", 8)), ("PNG 2×", ("PNG", 16)), ("SVG", ("SVG", 8))):
            self.format.addItem(label, item)
        controls.addWidget(self.format)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.stop)
        self.cancel.setEnabled(False)
        controls.addWidget(self.cancel)
        self.save = QPushButton("&Save…")
        self.save.setEnabled(False)
        self.save.clicked.connect(self.choose_output)
        controls.addWidget(self.save)
        QShortcut(QKeySequence.StandardKey.Save, self, activated=self.choose_output)
        self.set_theme(0)
        self.source.setFocus(Qt.FocusReason.OtherFocusReason)
        self.theme.currentIndexChanged.connect(self.set_theme)
        self.source.textChanged.connect(self.changed)
        for combo in (self.shape, self.frame, self.eye):
            combo.currentIndexChanged.connect(self.customized)
        for field in self.inks.values():
            field.textEdited.connect(self.customized)

    def combo(self, form, label, accessible, values):
        combo = QComboBox()
        combo.setAccessibleName(accessible)
        for text, value in values:
            combo.addItem(text, value)
        form.addRow(label, combo)
        return combo

    def set_theme(self, index):
        if index < len(self.themes):
            theme = self.themes[index]
            for key, combo in (("shape", self.shape), ("frame", self.frame), ("eye", self.eye)):
                before = combo.blockSignals(True)
                combo.setCurrentIndex(combo.findData(theme[key]))
                combo.blockSignals(before)
            for key, field in self.inks.items():
                field.setText(theme.get(key, ""))
        self.changed()

    def customized(self, *_):
        before = self.theme.blockSignals(True)
        self.theme.setCurrentIndex(len(self.themes))
        self.theme.blockSignals(before)
        self.changed()

    def style(self):
        return dict(shape=self.shape.currentData(), frame=self.frame.currentData(), eye=self.eye.currentData(), **{key: field.text().removeprefix("#").upper() for key, field in self.inks.items()})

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
        fmt, scale = self.format.currentData()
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
            event.accept()

    def reject(self):
        self.close()
