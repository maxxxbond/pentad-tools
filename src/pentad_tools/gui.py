"""Desktop window; the child payload and result are identical to the CLI."""

from collections import Counter
import json
from pathlib import Path
from PySide6.QtCore import QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from .image_formats import COMPRESSION_FORMAT_LABEL
from .catalog import TOOLS, validate_options
from .cli import runner_argv

# The form may hold files for switching tools, but never more than the
# largest batch any visible owner operation can accept.
MAX_GUI_INPUTS = max(spec.maximum for spec in TOOLS.values() if spec.gui)


def password_edit(value=""):
    widget = QLineEdit(value)
    # Qt counts UTF-16 code units; the validator applies the actual
    # character/UTF-8 length limits instead of silently cutting a valid value.
    widget.setMaxLength(1024)
    widget.setEchoMode(QLineEdit.EchoMode.Password)
    widget.setInputMethodHints(Qt.InputMethodHint.ImhHiddenText
                               | Qt.InputMethodHint.ImhSensitiveData
                               | Qt.InputMethodHint.ImhNoPredictiveText)
    return widget


class Inputs(QListWidget):
    filesDropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setAccessibleName("Files in processing order")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(
            u.isLocalFile() for u in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls() and all(
            u.isLocalFile() for u in event.mimeData().urls()
        ):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if all(u.isLocalFile() for u in urls):
                self.filesDropped.emit([u.toLocalFile() for u in urls])
                event.acceptProposedAction()
        else:
            super().dropEvent(event)


class Window(QMainWindow):
    finished = Signal(dict)

    def __init__(self, paths=()):
        super().__init__()
        self.setWindowTitle("Pentad Tools")
        self.resize(620, 450)
        self.setMinimumSize(335, 320)
        self.job = None
        self.closing = False
        self.results = []
        self.page = QWidget()
        self.setCentralWidget(self.page)
        layout = QVBoxLayout(self.page)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        # Keep the QR entry accessible without consuming a second full row
        # on compact editing forms.
        head = QHBoxLayout()
        layout.addLayout(head)
        self.tool = QComboBox()
        self.tool.setAccessibleName("Tool")
        for spec in TOOLS.values():
            if spec.gui:
                self.tool.addItem(spec.label, spec.id)
        self.tool.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        head.addWidget(self.tool, 1)
        self.option = QComboBox()
        head.addWidget(self.option)
        self.extra_panel = QWidget()
        self.extra_form = QFormLayout(self.extra_panel)
        self.extra_form.setContentsMargins(0, 0, 0, 0)
        self.extra_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.extra_widgets = {}
        self.password_confirmation = None
        layout.addWidget(self.extra_panel)
        files = QHBoxLayout()
        layout.addLayout(files)
        self.count = QLabel("Inputs")
        files.addWidget(self.count, 1)
        self.add = QPushButton("Add files…")
        self.remove = QPushButton("Remove")
        files.addWidget(self.remove)
        files.addWidget(self.add)
        self.qr_button = QPushButton("&QR…")
        self.qr_button.setAccessibleName("Create QR code")
        self.qr_button.setToolTip("Create a styled QR code")
        self.qr_button.clicked.connect(self.create_qr)
        files.addWidget(self.qr_button)
        self.inputs = Inputs()
        layout.addWidget(self.inputs, 1)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.state)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setMaximumHeight(74)
        self.result.setAccessibleName("Result")
        self.result.hide()
        layout.addWidget(self.result)
        foot = QHBoxLayout()
        layout.addLayout(foot)
        self.openDir = QPushButton("Open output folder")
        self.openDir.hide()
        foot.addWidget(self.openDir)
        foot.addStretch()
        self.cancel = QPushButton("Cancel")
        self.cancel.hide()
        foot.addWidget(self.cancel)
        self.run = QPushButton("Run")
        self.run.setDefault(True)
        foot.addWidget(self.run)
        self.add.clicked.connect(self.pick)
        self.remove.clicked.connect(self.remove_files)
        self.inputs.filesDropped.connect(self.add_files)
        self.inputs.itemSelectionChanged.connect(self.update_buttons)
        self.run.clicked.connect(self.start)
        self.cancel.clicked.connect(self.stop)
        self.openDir.clicked.connect(self.open_folder)
        self.tool.currentIndexChanged.connect(self.choose)
        QShortcut(QKeySequence.StandardKey.Open, self, activated=self.pick)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start)
        QShortcut(QKeySequence("Delete"), self.inputs, activated=self.remove_files)
        self.option.currentTextChanged.connect(self.refresh)
        QShortcut(
            QKeySequence("Alt+Up"), self.inputs, activated=lambda: self.move_current(-1)
        )
        QShortcut(
            QKeySequence("Alt+Down"),
            self.inputs,
            activated=lambda: self.move_current(1),
        )
        self.inputs.model().rowsMoved.connect(self.refresh)
        self.choose()
        self.add_files(paths)

    def create_qr(self):
        from .qr_dialog import QrDialog

        dialog = QrDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def spec(self):
        return TOOLS[self.tool.currentData()]

    def choose(self):
        spec = self.spec()
        blocked = self.option.blockSignals(True)
        try:
            self.option.clear()
            self.option.setEditable(spec.primary_kind == "size")
            self.option.addItems(spec.choices)
            if self.option.isEditable():
                self.option.lineEdit().setMaxLength(5)
        finally:
            self.option.blockSignals(blocked)
        self.option.setAccessibleName(spec.option or "Options")
        self.option.setToolTip(spec.option.capitalize())
        while self.extra_form.rowCount():
            self.extra_form.removeRow(0)
        self.extra_widgets = {}
        self.password_confirmation = None
        for field in spec.extra:
            if field.kind == "choice":
                widget = QComboBox()
                widget.addItems(field.choices)
                widget.setCurrentText(field.default)
                widget.currentTextChanged.connect(self.refresh)
            elif field.kind == "boolean":
                widget = QCheckBox()
                widget.setChecked(field.default)
                widget.toggled.connect(self.refresh)
            else:
                widget = password_edit(field.default) if field.kind == "secret" else QLineEdit(field.default)
                if field.kind != "secret":
                    widget.setMaxLength(1000 if field.kind == "pages" else 200)
                widget.setPlaceholderText(
                    {
                        "pixels": "Pixels",
                        "pages": "1-3, 5, 8-",
                        "time": "0:00",
                        "language": "eng+ukr",
                        "hash": "Hexadecimal",
                    }.get(field.kind, "")
                )
                widget.textChanged.connect(self.refresh)
            label = field.label or field.id.capitalize()
            widget.setAccessibleName(label)
            self.extra_form.addRow(label, widget)
            self.extra_widgets[field.id] = widget
        if spec.id == "pdf.lock":
            # Confirmation is a form-only safety check. The runner receives
            # one user password and never receives or stores the confirmation.
            self.password_confirmation = password_edit()
            self.password_confirmation.setAccessibleName("Confirm new password")
            self.password_confirmation.textChanged.connect(self.refresh)
            self.extra_form.addRow("Confirm new password", self.password_confirmation)
        self.extra_panel.setVisible(bool(spec.extra))
        self.refresh()

    def option_values(self):
        spec = self.spec()
        options = {spec.option: self.option.currentText()} if spec.option else {}
        options.update(
            {
                name: (
                    widget.currentText()
                    if isinstance(widget, QComboBox)
                    else (
                        widget.isChecked()
                        if isinstance(widget, QCheckBox)
                        else widget.text()
                    )
                )
                for name, widget in self.extra_widgets.items()
            }
        )
        return options

    def option_problem(self, values=None):
        spec = self.spec()
        values = self.option_values() if values is None else values
        try:
            validate_options(spec, values)
        except ValueError as error:
            return str(error)
        if self.password_confirmation is not None:
            confirmation = self.password_confirmation.text()
            if not confirmation:
                return "Confirm the new password"
            if confirmation != values.get("password"):
                return "The passwords do not match"
        return ""

    def update_option_visibility(self, values=None):
        spec = self.spec()
        values = self.option_values() if values is None else values
        fields = spec.fields
        self.option.setVisible(bool(spec.option and fields[0].active(values)))
        for field in spec.extra:
            self.extra_form.setRowVisible(
                self.extra_widgets[field.id], field.active(values)
            )

    def missing_backends(self, spec, values=None):
        names = [self.inputs.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(self.inputs.count())]
        return spec.missing(values=self.option_values() if values is None else values, names=names)

    def refresh(self, *_):
        spec = self.spec()
        values = self.option_values()
        self.update_option_visibility(values)
        count = self.inputs.count()
        missing = self.missing_backends(spec, values)
        problem = self.option_problem(values)
        self.count.setText(f"Files · {count}" if count else "Files")
        if missing:
            hint = "Requires " + ", ".join(missing) + " for this tool."
        elif not count:
            hint = "Add local files or drop them here."
        elif count < spec.minimum:
            hint = f"Add at least {spec.minimum} files. Drag to set their order."
        elif count > spec.maximum:
            hint = f"This tool accepts at most {spec.maximum} files."
        elif problem:
            hint = problem
        elif spec.id == "image.compress":
            hint = f"Keeps the image format ({COMPRESSION_FORMAT_LABEL}). Choose Convert for other formats. Originals are kept."
        elif spec.id == "pdf.lock":
            hint = "Creates a protected copy; keep the password somewhere safe. The original is kept."
        elif spec.id == "pdf.unlock":
            hint = "Creates an unprotected copy. The protected original is kept."
        elif spec.id == "archive.extract":
            hint = "Extracts into a new folder; links and unsafe paths are rejected. Originals are kept."
        elif spec.id == "archive.create":
            hint = "Packs selected files into a new archive; originals are kept."
        elif spec.id == "media.vertical":
            hint = "Exports a 9:16 copy with optional plain caption; originals are kept."
        elif spec.id in ("media.subtitles", "media.silence"):
            hint = "Local processing requires the small Whisper model already cached; no download."
        else:
            hint = (
                "Reads files without modifying them."
                if spec.read_only
                else "Creates new results next to the first input; originals are kept."
            )
        self.state.setText(hint)
        self.results = []
        self.result.hide()
        self.openDir.hide()
        self.update_buttons(missing, problem)

    def update_buttons(self, missing=None, problem=None):
        spec = self.spec()
        ready = self.job is None and spec.minimum <= self.inputs.count() <= spec.maximum
        # A refresh already checked the same tool. Selection/busy updates still
        # check live availability when a valid job could actually start.
        self.run.setEnabled(
            ready
            and not (self.option_problem() if problem is None else problem)
            and not (self.missing_backends(spec) if missing is None else missing)
        )
        self.remove.setEnabled(self.job is None and bool(self.inputs.selectedItems()))

    def pick(self):
        if self.job:
            return
        spec = self.spec()
        pattern = " ".join("*." + e for e in spec.extensions)
        filt = (
            ("Matching files (" + pattern + ");;All files (*)")
            if pattern
            else "All files (*)"
        )
        files, _ = QFileDialog.getOpenFileNames(self, "Add files", "", filt)
        self.add_files(files)

    def add_files(self, paths):
        if self.job or not paths:
            return
        known = {
            self.inputs.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.inputs.count())
        }
        pending = []
        for source in paths:
            p = Path(source).expanduser().absolute()
            name = str(p)
            if name in known or not p.is_file():
                continue
            if len(known) >= MAX_GUI_INPUTS:
                self.state.setText(f"Up to {MAX_GUI_INPUTS} files at a time. No files were added; split the selection into batches.")
                return
            pending.append(p)
            known.add(name)
        # Admit the whole valid batch before touching the list. An overflowing
        # drop cannot add some files or clear an existing result/draft.
        for p in pending:
            item = QListWidgetItem(p.name)
            item.setToolTip(str(p))
            item.setData(Qt.ItemDataRole.UserRole, str(p))
            self.inputs.addItem(item)
        self._disambiguate()
        self.refresh()

    def _disambiguate(self):
        items = [self.inputs.item(i) for i in range(self.inputs.count())]
        paths = [Path(item.data(Qt.ItemDataRole.UserRole)) for item in items]
        names = Counter(p.name for p in paths)
        for item, p in zip(items, paths):
            item.setText(
                p.name if names[p.name] == 1 else f"{p.name} · {p.parent}"
            )

    def move_current(self, delta):
        if self.job:
            return
        i = self.inputs.currentRow()
        target = i + delta
        if i < 0 or not 0 <= target < self.inputs.count():
            return
        item = self.inputs.takeItem(i)
        self.inputs.insertItem(target, item)
        self.inputs.setCurrentRow(target)
        self.refresh()

    def remove_files(self):
        if self.job:
            return
        for item in self.inputs.selectedItems():
            self.inputs.takeItem(self.inputs.row(item))
        self._disambiguate()
        self.refresh()

    def set_busy(self, busy):
        for widget in (self.tool, self.option, self.extra_panel, self.add, self.inputs):
            widget.setEnabled(not busy)
        self.cancel.setVisible(busy)
        self.cancel.setEnabled(busy)
        self.progress.setVisible(busy)
        self.update_buttons()

    def start(self):
        if self.job or not self.run.isEnabled():
            return
        spec = self.spec()
        uris = [
            Path(self.inputs.item(i).data(Qt.ItemDataRole.UserRole)).as_uri()
            for i in range(self.inputs.count())
        ]
        data = json.dumps(
            {
                "operation": spec.id,
                "inputs": uris,
                "options": validate_options(spec, self.option_values()),
            },
            ensure_ascii=True,
        ).encode()
        # Keep the password in the dispatch buffer only; never in a draft
        # or visible field after starting. Signal blocking avoids refreshing
        # the form or clearing the result mid-dispatch.
        for field in spec.extra:
            if field.kind == "secret":
                widget = self.extra_widgets[field.id]
                blocked = widget.blockSignals(True)
                widget.clear()
                widget.blockSignals(blocked)
        if self.password_confirmation is not None:
            blocked = self.password_confirmation.blockSignals(True)
            self.password_confirmation.clear()
            self.password_confirmation.blockSignals(blocked)
        self.result.hide()
        self.results = []
        self.openDir.hide()
        self.state.setText("Working…")
        proc = QProcess(self)
        self.job = proc

        def ready():
            nonlocal data
            try:
                if self.job is proc:
                    proc.write(data)
                    proc.closeWriteChannel()
            finally:
                data = b""

        def finished(code, status):
            nonlocal data
            data = b""
            self.complete(proc)

        def failed(error):
            nonlocal data
            if error == QProcess.ProcessError.FailedToStart:
                data = b""
                self.complete(proc, "Could not start the file tool.")

        proc.started.connect(ready)
        proc.finished.connect(finished)
        proc.errorOccurred.connect(failed)
        self.set_busy(True)
        cmd = runner_argv()
        proc.start(cmd[0], cmd[1:])

    def stop(self):
        if self.job:
            self.state.setText("Canceling…")
            self.cancel.setEnabled(False)
            self.job.terminate()

    def complete(self, proc, error=""):
        if self.job is not proc:
            return
        try:
            answer = json.loads(bytes(proc.readAllStandardOutput()))
        except (ValueError, UnicodeError):
            answer = {
                "ok": False,
                "reason": error or "The file tool stopped before returning a result.",
            }
        self.job = None
        proc.deleteLater()
        self.set_busy(False)
        if answer.get("ok"):
            self.results = answer.get("outputs") or []
            self.state.setText(
                answer.get("summary")
                or (f"Saved {len(self.results)} file(s)." if self.results else "Done.")
            )
            display = answer.get("text") or "\n".join(
                QUrl(item["uri"]).toLocalFile() for item in self.results
            )
            self.result.setPlainText(display)
            self.result.setVisible(bool(display))
            self.openDir.setVisible(bool(self.results))
        else:
            self.state.setText(answer.get("reason") or "File operation failed")
        self.finished.emit(answer)
        if self.closing:
            self.close()

    def open_folder(self):
        if self.results:
            path = Path(QUrl(self.results[0]["uri"]).toLocalFile())
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    def closeEvent(self, event):
        if self.job:
            event.ignore()
            self.closing = True
            self.stop()
        else:
            super().closeEvent(event)


def launch(files):
    app = QApplication.instance() or QApplication(["pentad-tools"])
    app.setApplicationName("Pentad Tools")
    app.setDesktopFileName("com.github.maxxxbond.PentadTools")
    w = Window(files)
    w.show()
    return app.exec()
