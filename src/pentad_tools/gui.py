"""Standalone Tools drawer. Only an explicit Run dispatches to the v1 runner."""

from collections import Counter
import json
import os
import re
import signal
import sys
import time
from pathlib import Path
from urllib.parse import unquote
from PySide6.QtCore import QEvent, QPoint, QProcessEnvironment, QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QActionGroup, QColor, QDesktopServices, QIcon, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QPlainTextEdit, QProgressBar, QWidget,
)
from .appearance import Button, Stage, font, glyph, stylesheet, thumbnail
from .catalog import TOOLS
from .system_appearance import SystemAppearance
from .qt_density import capture_native_style
from .density import DEFAULT as DEFAULT_DENSITY
from .theme import MODE_LABELS, MODES as APPEARANCE_MODES
from .cli import runner_argv
from .panel import Catalog, Dial, MODES, box, fits, group_for, label, matches, option_text, scroll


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


def panel_initial_size(value):
    """Compositor-supplied logical workarea, before the first Wayland commit."""
    match = re.fullmatch(r"([0-9]{3})x([0-9]{3,5})", value or "")
    if not match:
        return 390, 760
    width, height = map(int, match.groups())
    return (width, height) if 320 <= width <= 390 and 360 <= height <= 32768 else (390, 760)


class Window(QMainWindow):
    finished = Signal(dict)

    def __init__(self, paths=(), *, shell_panel=False):
        super().__init__()
        self.shell_panel = shell_panel
        self.density=DEFAULT_DENSITY
        self._density_updates=0
        self._density_screen_handle=None
        self._last_panel_focus = 0.0
        if shell_panel:
            self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setObjectName("tools")
        self.setWindowTitle("Pentad Tools")
        self.resize(*(panel_initial_size(os.environ.get("PENTAD_GNOME_PANEL_SIZE"))
                      if shell_panel else (390, 760)))
        self.setMinimumSize(320, 360)
        self.setAcceptDrops(True)
        self.setFont(font())
        self.setLayoutDirection(Qt.LeftToRight)
        self.job = None
        self.closing = False
        self.results = []
        self.operation = ""
        self.value = ""
        self.page = QWidget()
        self.setCentralWidget(self.page)
        layout = box(self.page)
        layout.setContentsMargins(8, 8, 8, 8)

        self.header = QWidget()
        head = box(self.header, horizontal=True)
        self.head_layout=head
        self.back = Button("Back to tools", self.go_back, "icon", "arrow-back")
        head.addWidget(self.back)
        self.title = label(role="heading")
        head.addWidget(self.title, 1)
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
        self.catalog = Catalog(self.choose, self.pick, self.toggle_theme)
        layout.addWidget(self.catalog, 1)
        self.editor, content = scroll()
        self.content_layout=content
        layout.addWidget(self.editor, 1)
        content.setSpacing(12)
        self.drop = Button("Drop files here", self.pick, "landing", "input", "or choose local files")
        content.addWidget(self.drop)
        self.stage = Stage()
        content.addWidget(self.stage)
        self.dial = Dial(self.choose)
        content.addWidget(self.dial)
        self.option_name = label()
        content.addWidget(self.option_name)
        self.options = []
        self.track = QWidget()
        self.track.setObjectName("track")
        self.track.setFixedHeight(34)
        segments = box(self.track, gap=0, horizontal=True)
        segments.setContentsMargins(3, 3, 3, 3)
        for i in range(max(len(spec.choices) for spec in TOOLS.values())):
            button = Button("", lambda index=i: self.set_option(index), "segment")
            button.setCheckable(True)
            button.step.connect(lambda delta, index=i: self.step_option(index+delta))
            self.options.append(button)
            segments.addWidget(button)
        content.addWidget(self.track)
        self.state = label()
        content.addWidget(self.state)
        self.run = Button("Run", self.start, "primary")
        content.addWidget(self.run)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setTabChangesFocus(True)
        self.result.setAcceptDrops(False)
        self.result.setFixedHeight(112)
        self.result.setAccessibleName("Result")
        content.addWidget(self.result)
        self.openDir = Button("Show in folder", self.open_folder, "primary")
        content.addWidget(self.openDir)
        if self.shell_panel:
            # A tall compositor-owned drawer leaves its extra viewport space
            # below the editor controls, rather than stretching text labels.
            content.addStretch(1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        layout.addWidget(self.progress)
        self.cancel = Button("Cancel", self.stop, "primary")
        layout.addWidget(self.cancel)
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
        self.appearance = SystemAppearance(parent=self)
        self.appearance.changed.connect(self.apply_theme)
        self.appearance.densityChanged.connect(self.apply_density)
        self.apply_density(self.appearance.density)
        self.apply_theme(self.appearance.current)
        self.refresh()
        self.add_files(paths)
        self.catalog.search.setFocus()
        if self.shell_panel:
            # Native compositor owns visibility and focus; local messages carry no file data.
            key = QShortcut(QKeySequence("Ctrl+Escape"), self, activated=self.request_panel_hide)
            key.setContext(Qt.WindowShortcut)
            QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        # Only a genuine local pointer press in this owned panel. External
        # drag offers, mouse moves, synthetic Qt events and other windows are ignored.
        if (self.shell_panel and event.type() == QEvent.MouseButtonPress
                and event.spontaneous() and event.button() == Qt.LeftButton
                and isinstance(watched, QWidget) and watched.window() is self):
            now = time.monotonic()
            if now - self._last_panel_focus >= .075:
                self._last_panel_focus = now
                print("FOCUS", flush=True)
        return super().eventFilter(watched, event)

    def request_panel_hide(self):
        if self.shell_panel:
            print("HIDE", flush=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_preview()

    def fit_preview(self):
        rows = min(3 if self.height() >= 500 else 2, self.inputs.count())
        d=self.density
        self.inputs.setFixedHeight(rows*d.list_row+4)
        room=self.height()-416-d.list_row*max(0,rows-1)-2*(d.button-34)-5*(d.section_gap-12)
        self.stage.setFixedHeight(max(110,min(220,round((self.width()-2*d.editor)*.56),room)))

    def showEvent(self,event):
        super().showEvent(event)
        handle=self.windowHandle()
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
        pad=d.editor if self.operation else d.outer
        self.page.layout().setContentsMargins(pad,pad,pad,pad)
        self.page.layout().setSpacing(d.gap_y)
        self.head_layout.setSpacing(d.gap_x)
        if hasattr(self,"heading_layout"):self.heading_layout.setSpacing(d.gap_x)
        self.files_layout.setSpacing(d.tight_y);self.file_buttons_layout.setSpacing(d.tight_x)
        self.content_layout.setSpacing(d.section_gap)
        self.track.setFixedHeight(d.chip+6)
        self.catalog.apply_density(d)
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

    def apply_theme(self, state):
        self.colors = state.roles
        self.dark = state.scheme == "dark"
        self.catalog.theme.symbol = "light-mode" if self.dark else "dark-mode"
        hint = f"Appearance: {MODE_LABELS[state.mode]} ({state.scheme}{', high contrast' if state.high_contrast else ''})"
        self.catalog.theme.setAccessibleName(hint)
        self.catalog.theme.setToolTip(hint)
        self.setStyleSheet(stylesheet(self.colors))
        # Keep raster previews intact while repainting theme-owned file glyphs.
        for i in range(self.inputs.count()):
            item = self.inputs.item(i)
            if not item.data(Qt.UserRole+2):
                item.setIcon(QIcon(QPixmap.fromImage(glyph("input", self.colors["textMuted"], 20))))
        self.update()

    def toggle_theme(self):
        # One compact affordance, explicit modes; no new persistent controls.
        menu = QMenu(self.catalog.theme)
        menu.setAccessibleName("Appearance mode")
        menu.setFont(font())
        palette=menu.palette()
        for role,token in ((QPalette.WindowText,"text"),(QPalette.Text,"text"),
                           (QPalette.Window,"surfaceRaised"),(QPalette.Base,"surfaceRaised"),
                           (QPalette.Highlight,"surfaceOverlay"),(QPalette.HighlightedText,"text")):
            palette.setColor(role,QColor(self.colors[token]))
        menu.setPalette(palette)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for mode in APPEARANCE_MODES:
            action = menu.addAction(MODE_LABELS[mode])
            action.setCheckable(True)
            group.addAction(action)
            action.setChecked(self.appearance.mode == mode)
            action.triggered.connect(lambda _checked, m=mode: self.use_theme(m))
        menu.aboutToHide.connect(menu.deleteLater)
        anchor = self.catalog.theme.mapToGlobal(QPoint(0, -menu.sizeHint().height()))
        menu.popup(anchor)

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
        elif self.operation:
            self.go_back()
        else:
            self.catalog.filter("All")

    def go_back(self):
        if self.job:
            return
        self.operation = ""
        self.refresh()
        self.catalog.search.setFocus(Qt.BacktabFocusReason)

    def choose(self, op, preset="", focus=True):
        if self.job:
            return
        spec = TOOLS[op]
        if self.operation == op and not preset:
            self.dial.modes[op].setChecked(True)
            return
        self.operation = op
        self.value = preset or (spec.choices[0] if spec.choices else "")
        self.refresh()
        if focus:
            self.editor.verticalScrollBar().setValue(0)
            (self.dial.modes[op] if self.inputs.count() else self.drop).setFocus(Qt.TabFocusReason)

    def step_option(self, index):
        if 0 <= index < len(self.spec().choices):
            button = self.options[index]
            button.setFocus(Qt.TabFocusReason)
            button.click()

    def set_option(self, index):
        if self.job:
            return
        choice = self.spec().choices[index]
        if self.value == choice:
            self.options[index].setChecked(True)
            return
        self.value = choice
        self.refresh()

    def spec(self):
        return TOOLS[self.operation]

    def paths(self):
        return [Path(self.inputs.item(i).data(Qt.UserRole)) for i in range(self.inputs.count())]

    def status(self, text, role="caption"):
        self.state.setText(text)
        self.state.setProperty("role", role)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def refresh(self, *_):
        self.reveal.stop()
        self.notice.hide()
        self.results = []
        self.result.clear()
        self.result.hide()
        self.openDir.hide()
        paths = self.paths()
        count = len(paths)
        editing = bool(self.operation)
        pad = self.density.editor if editing else self.density.outer
        self.page.layout().setContentsMargins(pad, pad, pad, pad)
        self.catalog.setVisible(not editing)
        self.header.setVisible(editing)
        self.editor.setVisible(editing)
        self.run.setVisible(editing and not self.job)
        self.selection.setVisible(bool(count))
        self.fit_preview()
        total = sum(self.inputs.item(i).data(Qt.UserRole+1) for i in range(count))
        size = f"{total/1024:.1f} KB" if total < 1024**2 else f"{total/1024**2:.1f} MB"
        self.count.setText(("1 file" if count == 1 else f"{count} files") + " · " + size)
        self.update_buttons()
        if not editing:
            self.stage.display(None, "input", "")
            self.catalog.paths = paths
            self.catalog.filter("All")
            return
        spec = self.spec()
        title, _, _, symbol, _ = group_for(spec.id)
        self.title.setText(title)
        self.drop.setVisible(not count)
        self.stage.setVisible(bool(count))
        self.run.kind = "primary"
        self.dial.show_actions(spec.id, paths)
        self.track.setVisible(bool(spec.option))
        option = {"size":"Maximum side", "width":"Width", "transform":"Turn"}.get(
            spec.option, spec.option.capitalize())
        self.option_name.setText(option)
        self.option_name.setVisible(bool(spec.option))
        for i, button in enumerate(self.options):
            button.setVisible(i < len(spec.choices))
            if i < len(spec.choices):
                choice = spec.choices[i]
                button.setText(option_text(choice))
                button.setAccessibleName(option + " " + button.text())
                button.setChecked(choice == self.value)
        verb = {"pdf.text":"Extract text", "media.audio":"Extract audio"}.get(spec.id, MODES[spec.id][0])
        if count > 1 and spec.id != "pdf.merge":
            verb += f" {count} files"
        self.run.setText(verb)
        self.run.setAccessibleName(verb)
        if paths:
            before = paths[0].suffix[1:].upper()[:12] or "File"
            after = option_text(self.value) or verb
            if spec.option in ("size", "width") and self.value.isdigit():
                after = ("Max " if spec.option == "size" else "") + self.value + " px"
            self.stage.display(paths[0], symbol, f"{before}  →  {after}",
                               self.value if spec.option == "transform" else "")
        missing = spec.missing()
        if missing:
            self.status("Requires " + ", ".join(missing) + " on PATH.", "error")
        elif not matches(spec, paths):
            self.status("Incompatible selection. Remove files or choose another tool.", "error")
        elif count < spec.minimum:
            self.status("Add at least two PDFs. Drag to reorder or use Alt+Up and Alt+Down."
                        if spec.minimum == 2 else "Choose a file to continue.")
        elif count > spec.maximum:
            self.status(f"This action accepts at most {spec.maximum} files.", "error")
        elif spec.id in {"checksum", "image.ocr", "pdf.text"}:
            self.status("Reads files without modifying them.")
        else:
            self.status("Saves beside the first file. Originals stay unchanged.")

    def update_buttons(self):
        self.remove.setEnabled(not self.job and bool(self.inputs.selectedItems()))
        self.run.setEnabled(bool(self.operation) and not self.job and bool(self.inputs.count())
                            and not self.spec().missing() and fits(self.spec(), self.paths()))

    def pick(self):
        if self.job:
            return
        extensions = self.spec().extensions if self.operation else ()
        pattern = " ".join("*." + e for e in extensions)
        filt = f"Matching files ({pattern});;All files (*)" if pattern else "All files (*)"
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", filt)
        self.add_files(files)

    def reject_files(self):
        self.notice.setText("Choose local files only. Nothing was added.")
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
            if len(known.union(pending)) > max(spec.maximum for spec in TOOLS.values()):
                self.notice.setText("Too many files for any action. Nothing was added.")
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
        if self.operation and not matches(self.spec(), self.paths()):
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
        self.progress.setVisible(busy)
        self.run.setVisible(not busy)
        self.update_buttons()
        if busy:
            self.cancel.setFocus()

    def start(self):
        if self.job or not self.operation or not self.run.isEnabled():
            return
        spec = self.spec()
        uris = [path.as_uri() for path in self.paths()]
        data = json.dumps(
            {
                "operation": spec.id,
                "inputs": uris,
                "options": (
                    {spec.option: self.value} if spec.option else {}
                ),
            },
            ensure_ascii=True,
        ).encode()
        self.refresh()
        if not self.run.isEnabled():
            return
        self.status("Working…")
        proc = QProcess(self)
        self.job = proc
        if self.shell_panel:
            env = QProcessEnvironment.systemEnvironment()
            env.insert("PENTAD_TOOL_PARENT_PID", str(os.getpid()))
            for variable in ("WAYLAND_SOCKET", "WAYLAND_DISPLAY", "DISPLAY", "PENTAD_GNOME_ADAPTER", "PENTAD_GNOME_PANEL_SIZE"):
                env.remove(variable)
            proc.setStandardErrorFile(QProcess.nullDevice())
            proc.setProcessEnvironment(env)
            # Stream result bytes and bound memory even if a worker fails.
            self._panel_output = bytearray()
            self._panel_overflow = False
            def drain():
                chunk = bytes(proc.readAllStandardOutput())
                if len(self._panel_output) + len(chunk) > 1024 * 1024:
                    self._panel_overflow = True
                    self.stop()
                elif not self._panel_overflow:
                    self._panel_output.extend(chunk)
            proc.readyReadStandardOutput.connect(drain)
            deadline = QTimer(proc)
            deadline.setSingleShot(True)
            deadline.timeout.connect(lambda: self.stop() if self.job is proc else None)
            deadline.start(3600 * 1000)

        def ready():
            proc.write(data)
            proc.closeWriteChannel()

        proc.started.connect(ready)
        proc.finished.connect(lambda code, status: self.complete(proc))
        proc.errorOccurred.connect(
            lambda error: self.complete(proc, "Could not start the file tool.")
            if error == QProcess.ProcessError.FailedToStart
            else None
        )
        self.set_busy(True)
        cmd = runner_argv()
        proc.start(cmd[0], cmd[1:])

    def stop(self):
        if self.job:
            self.state.setText("Canceling…")
            self.cancel.setEnabled(False)
            proc = self.job
            proc.terminate()
            if self.shell_panel:
                QTimer.singleShot(5000, lambda: proc.kill() if self.job is proc else None)

    def complete(self, proc, error=""):
        if self.job is not proc:
            return
        try:
            tail = bytes(proc.readAllStandardOutput())
            if self.shell_panel:
                if self._panel_overflow or len(self._panel_output) + len(tail) > 1024 * 1024:
                    raise ValueError("File tool result exceeds size limit")
                tail = bytes(self._panel_output) + tail
            answer = json.loads(tail)
            if not isinstance(answer, dict):
                raise ValueError("Invalid file tool response")
        except (ValueError, UnicodeError):
            answer = {
                "ok": False,
                "reason": error or ("The file tool returned an oversized result."
                    if self.shell_panel and self._panel_overflow else
                    "The file tool stopped before returning a result."),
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

    def reveal_outcome(self):
        self.editor.ensureWidgetVisible(self.result if self.result.isVisible() else self.state, 0, 8)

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
            if self.shell_panel:
                QApplication.instance().removeEventFilter(self)
            super().closeEvent(event)


def launch(files, *, shell_panel=False):
    app = QApplication.instance() or QApplication(["pentad-tools"])
    if shell_panel and app.platformName() != "wayland":
        print("GNOME Tools requires native Wayland.", file=sys.stderr)
        return 2
    capture_native_style(app)
    app.setStyle("Fusion")
    app.setApplicationName("Pentad Tools")
    app.setDesktopFileName("com.github.maxxxbond.PentadTools")
    w = Window(files, shell_panel=shell_panel)
    if shell_panel:
        # SIGTERM from the owned GNOME extension gets graceful Qt close/cancel.
        # Python signal handlers are dispatched while a small Qt timer re-enters Python.
        terminating = [False]
        def on_term(_signum, _frame):
            terminating[0] = True
        signal.signal(signal.SIGTERM, on_term)
        signal.signal(signal.SIGINT, on_term)
        keepalive = QTimer(w)
        def tick():
            if terminating[0]:
                keepalive.stop()
                w.close()
        keepalive.timeout.connect(tick)
        keepalive.start(100)
    w.show()
    return app.exec()
