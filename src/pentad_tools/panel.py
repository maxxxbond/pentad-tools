"""Presentation of the public v1 subset. Availability and limits come from catalog."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)
from .appearance import Button, font, icon
from .density import DEFAULT as DEFAULT_DENSITY
from .catalog import TOOLS


# group title, category, purpose, symbol and operation IDs, in Shell section order
GROUPS = (
    ("PDF tools", "Documents", "Merge PDFs or extract text", "picture-as-pdf",
     ("pdf.merge", "pdf.text")),
    ("Image converter", "Convert", "Convert, resize, rotate and flip photos", "image",
     ("image.convert", "image.resize", "image.rotate")),
    ("Video and audio", "Convert", "Make GIFs or extract audio", "movie",
     ("media.gif", "media.audio")),
    ("Checksum", "Files", "Calculate file hashes", "fingerprint", ("checksum",)),
    ("Image text", "Text", "Recognize text in images", "text-snippet", ("image.ocr",)),
)

MODES = {
    "image.convert": ("Convert", "swap-horiz"), "image.resize": ("Resize", "aspect-ratio"),
    "image.rotate": ("Rotate", "rotate-right"), "image.ocr": ("Recognize", "text-snippet"),
    "pdf.merge": ("Merge", "call-merge"), "pdf.text": ("To text", "text-snippet"),
    "media.gif": ("Make GIF", "gif-box"), "media.audio": ("Audio", "audio-file"),
    "checksum": ("Calculate", "fingerprint"),
}

PRESETS = (
    ("Merge PDFs", "pdf.merge", ""), ("To WebP", "image.convert", "webp"),
    ("To MP3", "media.audio", "mp3"), ("Resize to 1920", "image.resize", "1920"),
    ("To JPG", "image.convert", "jpg"), ("Read text", "image.ocr", ""),
    ("PDF to text", "pdf.text", ""), ("Make GIF", "media.gif", "480"),
)


def group_for(op):
    return next(group for group in GROUPS if op in group[-1])


def matches(spec, paths):
    return not spec.extensions or all(path.suffix.lower()[1:] in spec.extensions for path in paths)


def fits(spec, paths):
    return not paths or (spec.minimum <= len(paths) <= spec.maximum and matches(spec, paths))


def option_text(value):
    return {"webp":"WebP", "90":"Right", "270":"Left", "180":"180°", "flip-h":"Mirror", "flip-v":"Flip",
            "sha256":"SHA-256", "sha512":"SHA-512", "blake2b":"BLAKE2b"}.get(value, value.upper())


def label(text="", role="caption"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    widget.setFont(font(16, 500) if role == "heading" else font(12, 500))
    widget.setProperty("role", role)
    widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return widget


def box(widget=None, gap=8, horizontal=False):
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(gap)
    return layout


def scroll():
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    body = QWidget()
    area.setWidget(body)
    layout = box(body, 4)
    layout.setAlignment(Qt.AlignTop)
    return area, layout


class Search(QLineEdit):
    step = Signal(int)
    escape = Signal()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.setProperty("keyboard", event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason))
        self.style().unpolish(self)
        self.style().polish(self)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            icon(p, "search", self.window().colors["textMuted"], getattr(self.window(),"density",DEFAULT_DENSITY).inner+12, self.height()/2)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key_Down, Qt.Key_Up):
            self.step.emit(1 if event.key() == Qt.Key_Down else -1)
        elif event.key() == Qt.Key_Escape:
            self.escape.emit()
        else:
            super().keyPressEvent(event)


class Catalog(QWidget):
    def __init__(self, choose, pick, theme):
        super().__init__()
        self.choose = choose
        self.setObjectName("sheet")
        self.setAttribute(Qt.WA_StyledBackground)
        layout = box(self)
        layout.setContentsMargins(8, 8, 8, 8)
        filters = box(gap=4, horizontal=True)
        self.filters_layout = filters
        layout.addLayout(filters)
        self.filters = {}
        for name in ("All", "Documents", "Convert", "Files", "Text"):
            chip = Button(name, lambda n=name: self.filter(n), "chip")
            chip.setCheckable(True)
            self.filters[name] = chip
            chip.setMinimumWidth(36)
            chip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            filters.addWidget(chip)
        self.area, content = scroll()
        self.content_layout=content
        layout.addWidget(self.area, 1)
        self.quick = label("Quick actions")
        self.quick.setFixedHeight(28)
        self.quick.setIndent(14)
        content.addWidget(self.quick)
        grid = QGridLayout()
        self.grid_layout=grid
        grid.setSpacing(8)
        content.addLayout(grid)
        self.tiles = []
        for i in range(4):
            tile = Button("", lambda index=i: self.activate_tile(index), "tile")
            grid.addWidget(tile, i//2, i%2)
            self.tiles.append(tile)
        self.headings, self.rows = {}, {}
        for name, section, detail, symbol, ops in GROUPS:
            if section not in self.headings:
                heading = label(section)
                heading.setIndent(14)
                heading.setFixedHeight(28)
                self.headings[section] = heading
                content.addWidget(heading)
            row = Button(name, lambda key=name: self.open_row(key), "row", symbol, detail)
            self.rows[name] = row
            content.addWidget(row)
        self.empty = label("No compatible tools found. Clear the search or change the files.")
        content.addWidget(self.empty)
        self.landing = Button("Choose files", pick, "landing", "folder-open", "or drop local files here")
        layout.addWidget(self.landing)
        foot = box(horizontal=True)
        self.foot_layout=foot
        layout.addLayout(foot)
        self.search = Search()
        self.search.setAccessibleName("Find a tool or action")
        self.search.setPlaceholderText("Find a tool or action…")
        self.search.setFixedHeight(44)
        self.search.setFont(font())
        self.search.setAcceptDrops(False)
        self.search.setTextMargins(24, 0, 0, 0)
        self.search.textChanged.connect(self.update_rows)
        self.search.step.connect(self.step)
        self.search.returnPressed.connect(self.launch)
        self.search.escape.connect(lambda: self.filter("All"))
        foot.addWidget(self.search, 1)
        self.theme = Button("Appearance", theme, "icon", "light-mode")
        foot.addWidget(self.theme)
        self.previewing = False
        self.paths = []
        self.filter("All")

    def apply_density(self,d):
        self.layout().setContentsMargins(d.outer,d.outer,d.outer,d.outer)
        self.layout().setSpacing(d.gap_y)
        self.filters_layout.setSpacing(d.tight_x)
        self.content_layout.setSpacing(d.tight_y)
        self.grid_layout.setHorizontalSpacing(d.gap_x);self.grid_layout.setVerticalSpacing(d.gap_y)
        self.foot_layout.setSpacing(d.gap_x)
        for heading in (self.quick,*self.headings.values()):
            heading.setFixedHeight(d.heading);heading.setIndent(d.inner+6)
        self.search.setFixedHeight(d.search)
        self.search.setTextMargins(d.inner+16,0,0,0)

    def preview(self, incoming):
        # Never inspect file contents or submit an operation on hover.
        if not self.previewing:
            self.saved = self.paths, self.section, self.search.text(), self.area.verticalScrollBar().value()
        self.previewing = True
        self.paths = list(dict.fromkeys(self.saved[0] + incoming))
        self.filter("All")

    def target_at(self, point):
        if not self.previewing:
            return None
        target = None
        hit = self.childAt(point)
        for i, tile in enumerate(self.tiles):
            tile.highlighted = hit is tile
            tile.update()
            if tile.highlighted:
                target = self.presets[i][1:]
        for name, row in self.rows.items():
            row.highlighted = hit is row
            row.update()
            if row.highlighted:
                target = (self.targets[name], self.target_values[name])
        return target

    def end_preview(self):
        if self.previewing:
            self.previewing = False
            self.paths, section, query, y = self.saved
            self.saved = None
            self.filter(section)
            self.search.setText(query)
            self.area.verticalScrollBar().setValue(y)

    def activate_tile(self, index):
        _, op, value = self.presets[index]
        self.choose(op, value)

    def filter(self, section):
        self.section = section
        self.search.clear()
        self.update_rows()

    def update_rows(self):
        query = self.search.text().lower().split()
        for name, chip in self.filters.items():
            chip.setChecked(name == self.section)
            self.filters_layout.setStretchFactor(chip, chip.fontMetrics().horizontalAdvance(name) + (28 if chip.isChecked() else 14))
        self.presets = [
            p for p in PRESETS if fits(TOOLS[p[1]], self.paths) and not TOOLS[p[1]].missing()
        ][:4] if not query and self.section == "All" else []
        self.quick.setText("Release to choose an action" if self.previewing else "Quick actions")
        self.quick.setVisible(self.previewing or bool(self.presets))
        for index, tile in enumerate(self.tiles):
            tile.highlighted = False
            tile.setVisible(index < len(self.presets))
            if index < len(self.presets):
                text, op, value = self.presets[index]
                tile.setText(text)
                tile.setAccessibleName(text)
                tile.symbol = group_for(op)[3]
                tile.update()
        self.targets = {}
        self.target_values = {}
        sections = set()
        for name, section, detail, symbol, ops in GROUPS:
            row = self.rows[name]
            options = []
            for key in ops:
                spec = TOOLS[key]
                if not fits(spec, self.paths):
                    continue
                base = " ".join((name, section, spec.label, key, MODES[key][0])).lower()
                if all(word in base for word in query):
                    options.append((key, ""))
                    continue
                for value in spec.choices:
                    exact_labels = [title for title, op, preset in PRESETS if op == key and preset == value]
                    words = " ".join((base, value, option_text(value), *exact_labels)).lower()
                    if all(word in words for word in query):
                        options.append((key, value))
                        break
                else:
                    # Operations without choices can still have visible quick-action aliases.
                    aliases = [title for title, op, preset in PRESETS if op == key and not preset]
                    if aliases and all(word in " ".join((base, *aliases)).lower() for word in query):
                        options.append((key, ""))
            shown = bool(options) and self.section in ("All", section)
            row.setVisible(shown)
            row.highlighted = False
            if shown:
                op, value = options[0]
                self.targets[name] = op
                self.target_values[name] = value
                sections.add(section)
                missing = TOOLS[op].missing()
                action = next((title for title, key, preset in PRESETS if key == op and preset == value),
                              TOOLS[op].label + " · " + option_text(value) if value else TOOLS[op].label)
                row.detail = ("Requires " + ", ".join(missing) if missing else
                              action if value or (query and len(options) == 1) else
                              TOOLS[op].label if len(options) == 1 and len(ops) > 1 else detail)
                row.setAccessibleDescription(row.detail)
                row.update()
        for section, heading in self.headings.items():
            heading.setVisible(section in sections and not query and self.section == "All")
        self.empty.setVisible(not self.targets)
        self.landing.setVisible(not self.paths)
        self.current = -1
        self.area.verticalScrollBar().setValue(0)

    def open_row(self, name):
        self.choose(self.targets[name], self.target_values[name])

    def launch(self):
        if self.targets:
            self.open_row(list(self.targets)[max(0, self.current)])

    def step(self, delta):
        if not self.targets:
            return
        self.current = max(0, min(len(self.targets)-1, self.current+delta))
        for i, key in enumerate(self.targets):
            row = self.rows[key]
            row.highlighted = i == self.current
            row.update()
            if row.highlighted:
                self.area.ensureWidgetVisible(row, 0, 8)


class Dial(QWidget):
    """Center the chosen mode when space allows. Keep every supported mode reachable."""

    def __init__(self, choose):
        super().__init__()
        self.setFixedHeight(68)
        self.modes = {}
        self.current = ""
        for key, (text, symbol) in MODES.items():
            button = Button(text, lambda op=key: choose(op, focus=False), "mode", symbol)
            button.setParent(self)
            button.setCheckable(True)
            button.step.connect(self.step)
            self.modes[key] = button

    def show_actions(self, op, paths):
        self.current = op
        self.visible_keys = [
            key for key in group_for(op)[-1] if key == op or fits(TOOLS[key], paths)
        ]
        for key, button in self.modes.items():
            button.setVisible(key in self.visible_keys)
            button.setChecked(key == op)
        self.position()

    def position(self):
        if not self.current:
            return
        ideal = (self.width()-76)//2 - self.visible_keys.index(self.current)*76
        start = max(0, min(ideal, self.width()-len(self.visible_keys)*76))
        for index, key in enumerate(self.visible_keys):
            self.modes[key].move(start+76*index, 0)

    def resizeEvent(self, event):
        self.position()

    def step(self, delta):
        index = self.visible_keys.index(self.current) + delta
        if 0 <= index < len(self.visible_keys):
            button = self.modes[self.visible_keys[index]]
            button.setFocus(Qt.TabFocusReason)
            button.click()
