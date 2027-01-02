"""The Tools window. Only an explicit Run dispatches to the v1 runner."""

from collections import Counter
import json
import sys
from pathlib import Path
from urllib.parse import unquote
from PySide6.QtCore import QEvent, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QListWidget, QListWidgetItem,
    QMainWindow, QPlainTextEdit, QProgressBar, QStyle, QWidget,
)
from .appearance import Button, Stage, font, glyph, stylesheet, thumbnail
from .catalog import TOOLS, validate_options
from .controls import Form, TextField, option_text, popup
from .image_formats import COMPRESSION_FORMAT_LABEL
from .system_appearance import SystemAppearance
from .qt_density import capture_native_style
from .density import DEFAULT as DEFAULT_DENSITY
from .theme import MODE_LABELS, MODES as APPEARANCE_MODES
from .cli import runner_argv
from .settings import PLACE_LABELS, PLACES, load, save
from . import extensions
from .extensions import store
from .extensions.manifest import ExtensionError, parse
from .extensions_page import Extensions
from .panel import MANAGE, QR, Catalog, Dial, box, fits, group_for, label, mode_for, plausible, scroll

# The window may hold files for switching tools, but never more than the
# largest batch any visible operation can accept.
MAX_GUI_INPUTS = max(spec.maximum for spec in TOOLS.values() if spec.gui)
PANEL_WIDTH = 560
PANEL_MARGIN = 12


def local_drop(mime):
    """Reject the entire offer on ambiguity. Never confirm a source-side move."""
    paths = []
    for url in mime.urls():
        if (not url.isValid() or not url.isLocalFile() or url.authority() not in ("", "localhost")
                or url.hasQuery() or url.hasFragment()):
            return []
        try:
            path = unquote(url.path(QUrl.FullyEncoded), errors="strict")
        except UnicodeError:
            return []
        if not path.startswith("/") or "\0" in path:
            return []
        paths.append(path)
    return paths


class Inputs(QListWidget):
    def __init__(self):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setIconSize(QSize(32, 32))
        self.setAccessibleName("Files in processing order")
        self.setAccessibleDescription("Alt+Up or Alt+Down to reorder. Delete to remove.")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

    def dragEnterEvent(self, event):
        if event.source() is self:
            super().dragEnterEvent(event)
        else:
            event.ignore()  # Bubble external drops to the whole window.


class Window(QMainWindow):
    finished = Signal(dict)
    reopen = Signal(str)

    def __init__(self, paths=(), choices=None):
        super().__init__()
        # Without saved choices, as in a test, nothing is written to disk.
        self.choices = choices
        self.overlay = None
        self.code = None
        self.density=DEFAULT_DENSITY
        self._density_updates=0
        self._density_screen_handle=None
        self.setObjectName("tools")
        self.setWindowTitle("Pentad Tools")
        self.resize(390, 760)
        self.setMinimumSize(320, 360)
        self.setAcceptDrops(True)
        self.setFont(font())
        self.setLayoutDirection(Qt.LeftToRight)
        self.job = None
        self.closing = False
        self.results = []
        self.operation = ""
        self.managing = False
        # What was done to the files so far, to do it again with one press.
        self.steps, self.earlier, self.handed, self.sent = [], [], None, None
        self.heard = b""
        self.seen = self.installed_now()
        extensions.refresh()
        self.page = QWidget()
        # A tiled or maximized window keeps the panel at a readable width.
        self.page.setMaximumWidth(PANEL_WIDTH)
        holder = QWidget()
        centered = box(holder, gap=0, horizontal=True)
        centered.addStretch(1)
        centered.addWidget(self.page, 1000)
        centered.addStretch(1)
        self.setCentralWidget(holder)
        layout = box(self.page)
        layout.setContentsMargins(8, 8, 8, 8)

        self.header = QWidget()
        head = box(self.header, horizontal=True)
        self.head_layout=head
        self.back = Button("Back to tools", self.go_back, "icon", "arrow-back")
        head.addWidget(self.back)
        self.title = label(role="heading")
        head.addWidget(self.title, 1)
        self.leave = Button("Close", self.close, "icon", "close")
        self.leave.hide()
        head.addWidget(self.leave)
        layout.addWidget(self.header)

        self.selection = QWidget()
        files = box(self.selection, gap=4)
        self.files_layout=files
        self.inputs = Inputs()
        files.addWidget(self.inputs)
        self.inputs.itemSelectionChanged.connect(self.update_buttons)
        self.inputs.model().rowsMoved.connect(self.refresh)
        buttons = box(gap=4, horizontal=True)
        self.file_buttons_layout=buttons
        self.count = label()
        buttons.addWidget(self.count, 1)
        self.add = Button("Add", self.pick, "small")
        self.remove = Button("Remove", self.remove_files, "small")
        self.clear = Button("Clear", self.clear_files, "small")
        for button in (self.add, self.remove, self.clear):
            buttons.addWidget(button)
        files.addLayout(buttons)
        layout.addWidget(self.selection)
        self.notice = label(role="error")
        self.notice.hide()
        layout.addWidget(self.notice)
        self.catalog = Catalog(self.choose, self.pick, self.open_settings)
        layout.addWidget(self.catalog, 1)
        self.manager = None
        self.editor, content = scroll()
        self.content_layout=content
        layout.addWidget(self.editor, 1)
        content.setSpacing(12)
        self.drop = Button("Drop files here", self.pick, "landing", "input", "or choose local files")
        content.addWidget(self.drop)
        self.source = QPlainTextEdit()
        self.source.setAccessibleName("Text to work with")
        self.source.setPlaceholderText("Type or paste a text or a link")
        self.source.setFont(font())
        self.source.setTabChangesFocus(True)
        self.source.setAcceptDrops(False)
        self.source.setFixedHeight(92)
        self.source.textChanged.connect(self.refresh)
        content.addWidget(self.source)
        self.stage = Stage()
        content.addWidget(self.stage)
        self.dial = Dial(self.choose)
        content.addWidget(self.dial)
        self.form = Form()
        self.form.changed.connect(self.refresh)
        content.addWidget(self.form)
        self.state = label()
        content.addWidget(self.state)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setTabChangesFocus(True)
        self.result.setAcceptDrops(False)
        self.result.setFixedHeight(112)
        self.result.setAccessibleName("Result")
        content.addWidget(self.result)
        self.after = QWidget()
        line = box(self.after, horizontal=True)
        self.use = Button("Use in another tool", self.use_result, "quiet")
        self.keep = Button("Save as workflow", self.name_steps, "quiet")
        self.title_edit = TextField(hint="Name of the workflow")
        self.title_edit.setAccessibleName("Name of the workflow")
        self.title_edit.setMaxLength(40)
        self.title_edit.returnPressed.connect(self.save_steps)
        self.save_button = Button("Save", self.save_steps, "quiet")
        for widget in (self.use, self.keep, self.title_edit, self.save_button):
            line.addWidget(widget, 1)
        content.addWidget(self.after)
        self.after.hide()
        # A tall window leaves its spare room below, not between the labels.
        content.addStretch(1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        layout.addWidget(self.progress)
        # What to press next stays in one place, under the options.
        self.foot = QWidget()
        foot = box(self.foot, horizontal=True)
        self.foot_layout = foot
        self.run = Button("Run", self.start, "primary")
        self.openDir = Button("Show in folder", self.open_folder, "primary")
        self.cancel = Button("Cancel", self.stop, "primary")
        for button in (self.run, self.openDir, self.cancel):
            foot.addWidget(button, 1)
        layout.addWidget(self.foot)
        self.reveal = QTimer(self)
        self.reveal.setSingleShot(True)
        self.reveal.timeout.connect(self.reveal_outcome)
        self.progress.hide()
        self.cancel.hide()
        QShortcut(QKeySequence.StandardKey.Open, self, activated=self.pick)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.find)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start)
        for key, slot in (("Delete", self.remove_files), ("Alt+Up", lambda: self.move_current(-1)),
                          ("Alt+Down", lambda: self.move_current(1))):
            shortcut = QShortcut(QKeySequence(key), self.inputs, activated=slot)
            shortcut.setContext(Qt.WidgetShortcut)
        self.appearance = SystemAppearance((choices or {}).get("appearance", "system"), parent=self)
        self.appearance.changed.connect(self.apply_theme)
        self.appearance.densityChanged.connect(self.apply_density)
        self.apply_density(self.appearance.density)
        self.apply_theme(self.appearance.current)
        self.refresh()
        self.add_files(paths)
        self.catalog.search.setFocus()

    @property
    def option(self):
        """The control of the action's main option, or None."""
        return self.form.controls.get(self.spec().option) if self.operation else None

    @property
    def options(self):
        return getattr(self.option, "buttons", [])

    @property
    def value(self):
        return self.option.currentText() if self.option is not None else ""

    @property
    def qr_button(self):
        return self.catalog.rows["QR code"]

    def manage(self):
        """Open the page of extensions. It is made on first use."""
        if self.manager is None:
            self.manager = Extensions()
            self.manager.set_density(self.density)
            self.manager.changed.connect(self.sync)
            self.page.layout().insertWidget(self.page.layout().indexOf(self.editor), self.manager, 1)
        else:
            self.manager.fill()
        self.managing = True
        self.refresh()
        self.manager.link.setFocus(Qt.FocusReason.OtherFocusReason)

    @staticmethod
    def installed_now():
        """Changes when an extension comes, goes or is switched, also from the command line."""
        found = []
        for path in (store.root(), store.shell_root(), store.grants_path()):
            try:
                found.append(path.stat().st_mtime_ns)
            except OSError:
                found.append(0)
        return found

    def sync(self):
        """Bring the list in line with the extensions that are there."""
        if self.job:
            return
        self.seen = self.installed_now()
        extensions.refresh()
        self.catalog.sync()
        self.dial.sync()
        # Also an open action may have other options now.
        if "/" in self.operation:
            self.operation = ""
        self.refresh()

    def create_qr(self):
        from .qr_dialog import QrDialog

        if self.overlay:
            # The code takes the panel's place, and no second window opens.
            self.code = QrDialog(self, embedded=True)
            self.code.closed.connect(self.end_qr)
            self.page.hide()
            self.code.setGeometry(self.rect())
            self.code.show()
            self.code.source.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        dialog = QrDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def end_qr(self):
        if self.code is not None:
            code, self.code = self.code, None
            code.deleteLater()
            self.page.show()
            self.catalog.search.setFocus()

    def embed(self, overlay):
        """Become the content of the side panel, which draws the surface itself."""
        self.overlay = overlay
        self.leave.clicked.disconnect()
        self.leave.clicked.connect(overlay.leave)
        self.leave.show()
        self.apply_theme(self.appearance.current)
        self.refresh()

    def margin(self):
        # The side panel keeps one margin, so its title stays put between tools.
        return PANEL_MARGIN if self.overlay else self.density.editor if (self.operation or self.managing) else self.density.outer

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.code is not None:
            self.code.setGeometry(self.rect())
        self.fit_preview()

    def fit_preview(self):
        rows = min(3 if self.height() >= 500 else 2, self.inputs.count())
        d=self.density
        self.inputs.setFixedHeight(rows*d.list_row+4)
        # The preview gives its height to the options, so they stay in sight.
        gaps=d.section_gap*3+d.gap_y*4+2*d.editor
        room=(self.height()-gaps-self.dial.height()-2*d.button-d.chip-rows*d.list_row-44
              -(self.form.sizeHint().height() if self.operation else 0))
        self.stage.setVisible(bool(self.operation) and rows > 0 and room >= 96)
        self.stage.setFixedHeight(max(96,min(220,round((min(self.width(),PANEL_WIDTH)-2*d.editor)*.56),room)))

    def showEvent(self,event):
        super().showEvent(event)
        if hasattr(self, "appearance") and self.seen != self.installed_now():
            self.sync()
        handle=self.window().windowHandle()
        if handle is not None and handle is not self._density_screen_handle and hasattr(self,'appearance'):
            if self._density_screen_handle is not None:
                try:self._density_screen_handle.screenChanged.disconnect(self.appearance.geometry_changed)
                except (TypeError,RuntimeError):pass
            self._density_screen_handle=handle
            handle.screenChanged.connect(self.appearance.geometry_changed)

    def event(self,event):
        if event.type()==getattr(QEvent,'DevicePixelRatioChange',None) and hasattr(self,'appearance'):
            self.appearance.geometry_changed()
        return super().event(event)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.StyleChange and hasattr(self,'appearance'):
            self.appearance.style_changed()

    def apply_density(self,d):
        if d==self.density:return
        before=self.density
        self.density=d;self._density_updates+=1
        pad=self.margin()
        self.page.layout().setContentsMargins(pad,pad,pad,pad)
        self.page.layout().setSpacing(d.gap_y)
        self.head_layout.setSpacing(d.gap_x)
        if hasattr(self,"heading_layout"):self.heading_layout.setSpacing(d.gap_x)
        self.files_layout.setSpacing(d.tight_y);self.file_buttons_layout.setSpacing(d.tight_x)
        self.content_layout.setSpacing(d.section_gap)
        self.foot_layout.setSpacing(d.gap_x)
        self.form.set_density(d)
        self.catalog.apply_density(d)
        if self.manager is not None: self.manager.set_density(d)
        self.title_edit.set_density(d)
        for button in self.findChildren(Button): button.set_density(d)
        self.fit_preview()
        # Keep geometry-only changes local to the three native input widgets;
        # avoid repolishing the entire drawer when a desktop density changes.
        if before.inner!=d.inner:
            self.catalog.search.setStyleSheet(f'QLineEdit {{ padding: 0 {d.inner+4}px; }}')
            self.result.setStyleSheet(f'QPlainTextEdit {{ padding: {d.inner}px; }}')
        if (before.inner,before.list_row)!=(d.inner,d.list_row):
            self.inputs.setStyleSheet(f'QListWidget::item {{ height: {d.list_row}px; padding: 0 {d.inner}px; }}')

    def use_theme(self, name):
        self.appearance.set_mode(name)
        if self.choices is not None:
            save(appearance=name)

    def apply_theme(self, state):
        self.colors = state.roles
        self.dark = state.scheme == "dark"
        hint = f"Settings. Appearance: {MODE_LABELS[state.mode]} ({state.scheme}{', high contrast' if state.high_contrast else ''})"
        self.catalog.theme.setAccessibleName(hint)
        self.catalog.theme.setToolTip(hint)
        self.setStyleSheet(stylesheet(self.colors) + (
            "QMainWindow#tools, QDialog#tools { background: transparent; }" if self.overlay else ""))
        if self.overlay:
            self.overlay.update()
        # Keep raster previews intact while repainting theme-owned file glyphs.
        for i in range(self.inputs.count()):
            item = self.inputs.item(i)
            if not item.data(Qt.UserRole+2):
                item.setIcon(QIcon(QPixmap.fromImage(glyph("input", self.colors["textMuted"], 20))))
        self.update()

    def open_settings(self):
        popup(self.catalog.theme, "Settings", [
            ("Appearance", [(mode, MODE_LABELS[mode]) for mode in APPEARANCE_MODES],
             self.appearance.mode, self.use_theme),
            ("Open Tools as", [(place, PLACE_LABELS[place]) for place in PLACES],
             "panel" if self.overlay else "window", self.open_as),
        ])

    def open_as(self, place):
        if self.choices is not None:
            save(open=place)
        if place != ("panel" if self.overlay else "window") and not self.job:
            self.reopen.emit(place)

    def find(self):
        if not self.job:
            self.go_back()
            self.catalog.search.setFocus(Qt.ShortcutFocusReason)
            self.catalog.search.selectAll()

    def keyPressEvent(self, event):
        if event.key() != Qt.Key_Escape:
            super().keyPressEvent(event)
        elif self.job:
            self.stop()
        elif self.operation or self.managing:
            self.go_back()
        elif self.overlay and self.catalog.section == "All" and not self.catalog.search.text():
            self.overlay.leave()
        else:
            self.catalog.filter("All")

    def go_back(self):
        if self.job:
            return
        self.operation = ""
        if self.managing:
            self.managing = False
            self.manager.close_review()
            self.manager.say("")
        self.refresh()
        self.catalog.search.setFocus(Qt.BacktabFocusReason)

    def choose(self, op, preset="", focus=True):
        if self.job:
            return
        if op == QR:
            self.create_qr()
            return
        if op == MANAGE:
            self.manage()
            return
        self.managing = False
        if self.operation == op and not preset:
            self.dial.modes[op].setChecked(True)
            return
        if self.operation != op:
            self.operation = op
            self.form.build(TOOLS[op])
        if preset:
            blocked = self.form.blockSignals(True)
            self.option.setCurrentText(preset)
            self.form.blockSignals(blocked)
        self.refresh()
        if focus:
            self.editor.verticalScrollBar().setValue(0)
            (self.source if self.spec().text else self.dial.modes[op] if self.inputs.count() else self.drop).setFocus(Qt.TabFocusReason)

    def spec(self):
        return TOOLS[self.operation]

    def paths(self):
        return [Path(self.inputs.item(i).data(Qt.UserRole)) for i in range(self.inputs.count())]

    def status(self, text, role="caption"):
        self.state.setText(text)
        self.state.setProperty("role", role)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def option_problem(self, values):
        try:
            validate_options(self.spec(), values)
        except ValueError as error:
            return str(error)
        if self.form.confirmation is not None:
            confirmation = self.form.confirmation.text()
            if not confirmation:
                return "Confirm the new password"
            if confirmation != values.get("password"):
                return "The passwords do not match"
        return ""

    def missing_backends(self, values):
        return self.spec().missing(values=values, names=[str(path) for path in self.paths()])

    def refresh(self, *_):
        self.reveal.stop()
        self.notice.hide()
        self.results = []
        self.result.clear()
        self.result.hide()
        self.openDir.hide()
        self.after.hide()
        paths = self.paths()
        count = len(paths)
        editing = bool(self.operation)
        pad = self.margin()
        self.page.layout().setContentsMargins(pad, pad, pad, pad)
        self.catalog.setVisible(not editing and not self.managing)
        if self.manager is not None:
            self.manager.setVisible(self.managing and not editing)
        self.header.setVisible(editing or self.managing or bool(self.overlay))
        self.back.setVisible(editing or self.managing)
        self.editor.setVisible(editing)
        self.foot.setVisible(editing)
        self.run.setVisible(editing and not self.job)
        self.selection.setVisible(bool(count) and not self.managing)
        total = sum(self.inputs.item(i).data(Qt.UserRole+1) for i in range(count))
        size = f"{total/1024:.1f} KB" if total < 1024**2 else f"{total/1024**2:.1f} MB"
        self.count.setText(("1 file" if count == 1 else f"{count} files") + " · " + size)
        if not editing:
            self.fit_preview()
            self.update_buttons()
            self.stage.display(None, "input", "")
            self.title.setText("Extensions" if self.managing else "Tools")
            self.catalog.paths = paths
            self.catalog.filter("All")
            return
        spec = self.spec()
        self.form.show_active()
        self.fit_preview()
        values = self.form.values()
        missing = self.missing_backends(values)
        problem = self.option_problem(values)
        title, _, _, symbol, _ = group_for(spec.id)
        self.title.setText(title)
        self.drop.setVisible(not count and not spec.text)
        self.source.setVisible(spec.text)
        self.run.kind = "primary"
        self.dial.show_actions(spec.id, paths)
        verb = mode_for(spec.id)[2]
        if count > 1 and "/" not in spec.id and spec.id not in ("pdf.merge", "image.pdf", "archive.create"):
            verb += f" {count} files"
        self.run.setText(verb)
        self.run.setAccessibleName(verb)
        if paths:
            self.stage.display(paths[0], symbol, self.outcome(paths, values, verb),
                               self.value if spec.option == "transform" else "")
        if missing:
            self.status("Requires " + ", ".join(missing) + " for this action.", "error")
        elif not plausible(spec, paths):
            self.status("Incompatible selection. Remove files or choose another action.", "error")
        elif spec.text and not self.source.toPlainText().strip():
            self.status("Enter a text to continue.")
        elif not count and not spec.text:
            self.status("Choose a file to continue.")
        elif count < spec.minimum:
            self.status(f"Add at least {spec.minimum} files." if "/" in spec.id else "Add at least two PDFs. Drag to reorder or use Alt+Up and Alt+Down.")
        elif count > spec.maximum:
            self.status("This action takes one file at a time." if spec.maximum == 1 else
                        f"This action takes up to {spec.maximum} files.", "error")
        elif problem:
            self.status(problem + ".")
        else:
            self.status(self.promise(spec))
        self.update_buttons(missing, problem)

    def outcome(self, paths, values, verb):
        """What goes in and what comes out, in a few words for the preview."""
        spec = self.spec()
        before = paths[0].suffix[1:].upper()[:12] or "File"
        if len(paths) > 1:
            before = f"{len(paths)} files"
        after = verb
        if spec.id == "image.resize" and values["mode"] != "side":
            after = f"{values['width'] or '?'} × {values['height'] or '?'}"
        elif spec.option:
            after = option_text(self.value, f"{spec.id}.{spec.option}")
            if spec.option in ("size", "width") and self.value.isdigit() and spec.id != "media.fit":
                after = ("Max " if spec.option == "size" else "") + self.value + " px"
            elif spec.id == "pdf.split":
                after = after.lower() + " each" if self.value != "1" else "single pages"
        return f"{before}  →  {after}"

    @staticmethod
    def promise(spec):
        if "/" in spec.id and not spec.read_only:
            return ("Saves in the Pentad folder of your downloads." if spec.text else
                    "Saves beside the first file. Originals stay unchanged.")
        if spec.read_only or spec.id == "pdf.text":
            return "Reads files without modifying them."
        return {
            "image.compress": f"Keeps the image format ({COMPRESSION_FORMAT_LABEL}). Choose Convert for other formats.",
            "pdf.lock": "Creates a protected copy. Keep the password somewhere safe.",
            "pdf.unlock": "Creates an unprotected copy. The protected original is kept.",
            "archive.extract": "Extracts into a new folder. Links and unsafe paths are rejected.",
            "archive.create": "Packs the files into a new archive. Originals stay unchanged.",
            "media.vertical": "Exports a 9:16 copy. Originals stay unchanged.",
            "media.subtitles": "Works on this computer with the small Whisper model already cached. Nothing is downloaded.",
            "media.silence": "Works on this computer with the small Whisper model already cached. Nothing is downloaded.",
        }.get(spec.id, "Saves beside the first file. Originals stay unchanged.")

    def update_buttons(self, missing=None, problem=None):
        self.remove.setEnabled(not self.job and bool(self.inputs.selectedItems()))
        ready = False
        if self.operation and not self.job:
            spec, paths = self.spec(), self.paths()
            ready = (spec.minimum <= len(paths) <= spec.maximum and plausible(spec, paths)
                     and (not spec.text or bool(self.source.toPlainText().strip())))
        if ready:
            # A refresh already checked this action. Selection and busy updates
            # still look at live availability when a job could actually start.
            values = self.form.values()
            ready = not (self.option_problem(values) if problem is None else problem) and not (
                self.missing_backends(values) if missing is None else missing)
        self.run.setEnabled(ready)

    def pick(self):
        if self.job:
            return
        extensions = self.spec().extensions if self.operation else ()
        pattern = " ".join("*." + e for e in extensions)
        filt = f"Matching files ({pattern});;All files (*)" if pattern else "All files (*)"
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", filt)
        self.add_files(files)

    def reject_files(self):
        self.notice.setText("Choose local files only. No files were added.")
        self.notice.show()

    def dragEnterEvent(self, event):
        paths = local_drop(event.mimeData())
        if self.job or not event.possibleActions() & Qt.CopyAction or not paths:
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if not self.operation:
            self.catalog.preview([Path(p) for p in paths])
        else:
            self.notice.setText("Release to add files. Review the selection before running.")
            self.notice.show()

    def dragMoveEvent(self, event):
        if self.job or not event.possibleActions() & Qt.CopyAction:
            event.ignore()
            return
        if not self.operation:
            self.catalog.target_at(self.catalog.mapFrom(self, event.position().toPoint()))
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.catalog.end_preview()
        self.notice.hide()

    def dropEvent(self, event):
        paths = local_drop(event.mimeData())
        target = self.catalog.target_at(self.catalog.mapFrom(self, event.position().toPoint()))
        self.dragLeaveEvent(event)
        if not self.job and event.possibleActions() & Qt.CopyAction and paths and self.add_files(paths):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            if target and fits(TOOLS[target[0]], self.paths()):
                self.choose(*target)
        else:
            event.ignore()

    def add_files(self, paths):
        if self.job or not paths:
            return False
        known = set(self.paths())
        try:
            pending = list(dict.fromkeys(Path(source).absolute() for source in paths))
            if len(known.union(pending)) > MAX_GUI_INPUTS:
                self.notice.setText(f"Up to {MAX_GUI_INPUTS} files at a time. No files were added.")
                self.notice.show()
                return False
            for path in pending:
                str(path).encode("utf-8")
                if not path.is_file():
                    self.reject_files()
                    return False
        except (OSError, ValueError, RuntimeError):
            self.reject_files()
            return False
        for p in pending:
            if p not in known:
                item = QListWidgetItem(p.name)
                item.setData(Qt.UserRole, str(p))
                try:
                    size = p.stat().st_size
                    # Decode just the first input, never a whole dropped batch.
                    preview = thumbnail(p) if self.inputs.count() == 0 else None
                except OSError:
                    size, preview = 0, None
                item.setData(Qt.UserRole+1, size)
                has_preview = preview is not None and not preview.isNull()
                item.setData(Qt.UserRole+2, has_preview)
                if has_preview:
                    item.setIcon(QIcon(QPixmap.fromImage(preview)))
                else:
                    item.setIcon(QIcon(QPixmap.fromImage(glyph("input", self.colors["textMuted"], 20))))
                item.setData(Qt.AccessibleDescriptionRole, str(p))
                self.inputs.addItem(item)
        self._disambiguate()
        if self.operation and not plausible(self.spec(), self.paths()):
            self.go_back()
        else:
            self.refresh()
        return True

    def clear_files(self):
        if not self.job:
            self.inputs.clear()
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
        for widget in (self.header, self.editor, self.selection):
            widget.setEnabled(not busy)
        self.cancel.setVisible(busy)
        self.cancel.setEnabled(busy)
        self.progress.setRange(0, 0)
        self.progress.setVisible(busy)
        self.run.setVisible(not busy)
        self.update_buttons()
        if busy:
            self.cancel.setFocus()

    def start(self):
        if self.job or not self.operation or not self.run.isEnabled():
            return
        spec = self.spec()
        paths = self.paths()
        uris = [path.as_uri() for path in paths]
        try:
            options = validate_options(spec, self.form.values())
        except ValueError:
            return
        text = self.source.toPlainText() if spec.text else None
        data = json.dumps({"operation": spec.id, "inputs": uris, "options": options,
                           **({"text": text} if spec.text else {})}, ensure_ascii=True).encode()
        # A password is never remembered, so such a step cannot become part of a workflow.
        secret = any(field.kind == "secret" and field.id in options for field in spec.fields)
        self.sent = (text if spec.text else paths, None if secret else
                     list(getattr(spec, "steps", ())) or [(spec.id, options)])
        del options
        self.refresh()
        if not self.run.isEnabled():
            return
        # Keep a password in the dispatch buffer only, never in a visible field.
        self.form.clear_secrets()
        self.status("Working…")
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

        self.heard = b""
        proc.readyReadStandardError.connect(lambda: self.hear(proc))
        proc.started.connect(ready)
        proc.finished.connect(finished)
        proc.errorOccurred.connect(failed)
        self.set_busy(True)
        cmd = runner_argv()
        proc.start(cmd[0], cmd[1:] + (["--progress"] if "/" in spec.id else []))

    def hear(self, proc):
        """Show how far an extension or a workflow is."""
        *lines, self.heard = (self.heard + bytes(proc.readAllStandardError())).split(b"\n")
        self.heard = self.heard[-4096:]
        if self.job is not proc or not lines or not self.cancel.isEnabled():
            return
        try:
            said = json.loads(lines[-1])
            share, text = float(said["progress"]), str(said.get("status") or "")
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        self.progress.setRange(0, 1000)
        self.progress.setValue(round(1000 * min(1.0, max(0.0, share))))
        if text:
            self.status(text)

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
            if not isinstance(answer, dict):
                raise ValueError("Invalid file tool response")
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
            count = len(self.results)
            summary = "Saved 1 file." if count == 1 else f"Saved {count} files."
            self.status(answer.get("summary") or (summary if count else "Done."), "success")
            display = answer.get("text") or "\n".join(
                QUrl(item["uri"]).toLocalFile() for item in self.results
            )
            self.result.setFixedHeight(48 if self.results and len(self.results) == 1 else 112)
            self.result.setPlainText(display)
            self.result.setVisible(bool(display))
            self.openDir.setVisible(bool(self.results))
            self.offer_next(answer)
        else:
            self.status(answer.get("reason") or "File operation failed",
                        "caption" if answer.get("cancelled") else "error")
        if self.results:
            self.run.kind = "quiet"
            self.run.setText("Run again")
            self.run.setAccessibleName("Run again")
            first = Path(QUrl(self.results[0]["uri"]).toLocalFile())
            self.stage.display(first, group_for(self.operation)[3], "Done · " + first.name, done=True)
        self.run.setFocus()
        self.reveal.start(0)
        self.finished.emit(answer)
        if self.closing:
            self.close()

    # --- One tool after another ----------------------------------------------

    def offer_next(self, answer):
        """Let the result go into the next tool, and keep several steps as a workflow."""
        given, done = self.sent
        before = self.earlier if self.handed is not None and given == self.handed else []
        self.steps = None if before is None or done is None else before + done
        files = bool(self.results) and all(item.get("kind") == "file" for item in self.results)
        text = bool(answer.get("text")) and any(spec.text for spec in TOOLS.values())
        self.use.setVisible(files and len(self.results) <= MAX_GUI_INPUTS or text and not self.results)
        saveable = bool(before) and bool(self.steps)
        if saveable:
            try:
                parse(store.workflow("Workflow", self.steps))
            except ExtensionError:
                saveable = False
        self.keep.setVisible(saveable)
        self.title_edit.hide()
        self.save_button.hide()
        self.after.setVisible(not self.use.isHidden() or saveable)

    def use_result(self):
        paths = [Path(QUrl(item["uri"]).toLocalFile()) for item in self.results]
        text, steps = self.result.toPlainText(), self.steps
        self.go_back()
        self.inputs.clear()
        self.earlier = steps
        if paths:
            self.handed = paths
            self.add_files(paths)
        else:
            self.handed = text
            self.source.setPlainText(text)
            self.refresh()

    def name_steps(self):
        self.use.hide()
        self.keep.hide()
        self.title_edit.clear()
        self.title_edit.show()
        self.save_button.show()
        self.title_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0, self.reveal_outcome)

    def save_steps(self):
        name = self.title_edit.text().strip()
        if not name:
            self.title_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        try:
            saved = store.save_workflow(name, self.steps)
        except (ExtensionError, OSError) as error:
            self.status(str(error) or "Could not save the workflow", "error")
            return
        # The result stays in sight; only the lists change.
        self.seen = self.installed_now()
        extensions.refresh()
        self.catalog.sync()
        self.dial.sync()
        self.after.hide()
        self.status(f"Saved. {saved.name} is now in the list of tools.", "success")

    def reveal_outcome(self):
        self.editor.ensureWidgetVisible(self.after if not self.after.isHidden() else self.result if self.result.isVisible() else self.state, 0, 8)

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
            if hasattr(self, "appearance"):
                if self._density_screen_handle is not None:
                    try:self._density_screen_handle.screenChanged.disconnect(self.appearance.geometry_changed)
                    except (TypeError,RuntimeError):pass
                    self._density_screen_handle=None
                self.appearance.close()
            super().closeEvent(event)


def launch(files, place=None):
    """Open Tools. Returns the exit code, or what to open instead and its files."""
    from . import surface

    choices = load()
    kind = surface.choose() if (place or choices["open"]) == "panel" else ""
    app = QApplication.instance() or QApplication(["pentad-tools"])
    # Some desktops switch animations off. Qt reports that as a duration of zero.
    still = app.style().styleHint(QStyle.SH_Widget_Animation_Duration) == 0
    capture_native_style(app)
    app.setStyle("Fusion")
    app.setApplicationName("Pentad Tools")
    app.setDesktopFileName("com.github.maxxxbond.PentadTools")
    w = Window(files, choices)
    instead = []
    if kind:
        from .overlay import SLIDE, Overlay

        overlay = Overlay(w, kind, 0 if still else SLIDE)
        app.setQuitOnLastWindowClosed(False)
        if not overlay.open():
            print("The side panel could not open here.", file=sys.stderr)
            return "window", files
        overlay.listen()
        w.reopen.connect(lambda place: (instead.append(place), overlay.close()))
    else:
        w.show()
        w.reopen.connect(lambda place: (instead.append(place), w.close()))
    code = app.exec()
    return (instead[0], [str(path) for path in w.paths()]) if instead else code
