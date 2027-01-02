"""Presentation of the public v1 subset. Availability and limits come from catalog."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QScrollBar,
    QSizePolicy, QVBoxLayout, QWidget,
)
from .appearance import Button, font, icon
from .density import DEFAULT as DEFAULT_DENSITY
from .catalog import TOOLS
from .controls import option_text


# group title, category, purpose, symbol and operation IDs, in Shell section order
GROUPS = (
    ("PDF tools", "Documents", "Merge, split, shrink, protect", "picture-as-pdf",
     ("pdf.merge", "pdf.compress", "pdf.split", "pdf.extract", "pdf.delete", "pdf.rotate",
      "pdf.images", "pdf.text", "pdf.lock", "pdf.unlock")),
    ("Image converter", "Convert", "Convert, resize, shrink, turn", "image",
     ("image.convert", "image.resize", "image.rotate", "image.compress", "image.strip", "image.pdf")),
    ("Video and audio", "Convert", "GIFs, trimming, sound, subtitles", "movie",
     ("media.gif", "media.video", "media.trim", "media.fit", "media.vertical", "media.audio",
      "media.subtitles", "media.silence")),
    ("Archives", "Files", "Pack and unpack", "folder-zip", ("archive.create", "archive.extract")),
    ("Checksum", "Files", "Calculate and compare hashes", "fingerprint", ("checksum",)),
    ("Image to text", "Text", "Recognize text, read codes", "ocr", ("image.ocr", "image.barcode")),
    ("QR code", "Text", "Make a code from a link or text", "qr-code-2", ()),
)
QR = "qr.create"

# the word on the dial, its symbol and the verb on the button
MODES = {
    "image.convert": ("Convert", "swap-horiz", "Convert"),
    "image.resize": ("Resize", "aspect-ratio", "Resize"),
    "image.compress": ("Compress", "compress", "Compress"),
    "image.rotate": ("Rotate", "rotate-right", "Rotate"),
    "image.strip": ("Metadata", "location-off", "Remove metadata"),
    "image.pdf": ("To PDF", "picture-as-pdf", "Make PDF"),
    "image.ocr": ("Recognize", "ocr", "Recognize"),
    "image.barcode": ("Read code", "qr-code-2", "Read"),
    "pdf.merge": ("Merge", "call-merge", "Merge"),
    "pdf.compress": ("Compress", "compress", "Compress"),
    "pdf.split": ("Split", "call-split", "Split"),
    "pdf.extract": ("Extract", "content-cut", "Extract pages"),
    "pdf.delete": ("Delete", "delete", "Delete pages"),
    "pdf.rotate": ("Rotate", "rotate-right", "Rotate"),
    "pdf.images": ("To images", "image", "Render"),
    "pdf.text": ("To text", "text-snippet", "Extract text"),
    "pdf.lock": ("Protect", "lock", "Protect"),
    "pdf.unlock": ("Unlock", "lock-open", "Unlock"),
    "media.gif": ("To GIF", "gif-box", "Make GIF"),
    "media.video": ("Compress", "movie", "Compress"),
    "media.trim": ("Trim", "content-cut", "Trim"),
    "media.fit": ("For chat", "compress", "Fit"),
    "media.vertical": ("Vertical", "aspect-ratio", "Make vertical"),
    "media.audio": ("Audio", "audio-file", "Extract audio"),
    "media.subtitles": ("Subtitles", "short-text", "Write subtitles"),
    "media.silence": ("Silence", "space-bar", "Trim silence"),
    "archive.create": ("Pack", "folder-zip", "Pack"),
    "archive.extract": ("Extract", "unarchive", "Extract"),
    "checksum": ("Calculate", "fingerprint", "Calculate"),
}

PRESETS = (
    ("Merge PDFs", "pdf.merge", ""), ("To WebP", "image.convert", "webp"),
    ("To MP3", "media.audio", "mp3"), ("Resize to 1920", "image.resize", "1920"),
    ("To JPG", "image.convert", "jpg"), ("Read text", "image.ocr", ""),
    ("PDF to text", "pdf.text", ""), ("Make GIF", "media.gif", "480"),
    ("Shrink a PDF", "pdf.compress", "ebook"), ("Fit for chat", "media.fit", "10"),
    ("Unpack", "archive.extract", ""), ("Pack to ZIP", "archive.create", "zip"),
)
MANAGE = "extensions.manage"
OTHERS = "Extensions"


def groups():
    """The built-in tools, then one tool for each extension that is switched on."""
    others = {}
    for spec in TOOLS.values():
        if "/" in spec.id:
            others.setdefault(spec.extension, []).append(spec)
    found, taken = list(GROUPS), {group[0] for group in GROUPS} | {OTHERS}
    for owner, specs in others.items():
        name = specs[0].name if specs[0].name not in taken else f"{specs[0].name} ({owner})"
        taken.add(name)
        detail = specs[0].purpose if len(specs) == 1 else ", ".join(spec.label for spec in specs)
        found.append((name, OTHERS, detail, specs[0].symbol, tuple(spec.id for spec in specs)))
    return found


def group_for(op):
    return next(group for group in groups() if op in group[-1])


def mode_for(op):
    spec = TOOLS[op]
    return (spec.label, spec.symbol, spec.verb) if "/" in op else MODES[op]


def matches(spec, paths):
    if spec.text and paths:
        return False
    return not spec.extensions or all(path.suffix.lower()[1:] in spec.extensions for path in paths)


def fits(spec, paths):
    return not paths or (spec.minimum <= len(paths) <= spec.maximum and matches(spec, paths))


def plausible(spec, paths):
    """A name proves little: the worker follows links and recognizes contents.
    Only refuse files whose extension clearly belongs to another action."""
    if spec.text:
        return not paths
    if "/" in spec.id:
        # An extension is strict about names, also about ones with two parts such as .tar.gz.
        return not spec.extensions or all(
            path.name.lower().endswith(tuple("." + name for name in spec.extensions)) for path in paths)
    known = {extension for tool in TOOLS.values() if "/" not in tool.id for extension in tool.extensions}
    return not spec.extensions or all(
        (ext := path.suffix.lower()[1:]) in spec.extensions or ext not in known for path in paths)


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


class Scroll(QScrollArea):
    """Keeps its bar in the margin beside it, so the contents line up with everything else."""

    def __init__(self, gap):
        super().__init__()
        self.gap = gap
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bar = QScrollBar(Qt.Vertical)
        own = self.verticalScrollBar()
        own.rangeChanged.connect(self.follow)
        own.valueChanged.connect(self.bar.setValue)
        self.bar.valueChanged.connect(own.setValue)

    def follow(self, *_):
        own, host = self.verticalScrollBar(), self.parentWidget()
        if host is not None and self.bar.parent() is not host:
            self.bar.setParent(host)
        self.bar.setRange(own.minimum(), own.maximum())
        self.bar.setPageStep(own.pageStep())
        self.bar.setSingleStep(own.singleStep())
        self.bar.setValue(own.value())
        self.bar.setGeometry(self.geometry().right()+1+self.gap, self.y(), 6, self.height())
        self.bar.setVisible(host is not None and not self.isHidden() and own.maximum() > own.minimum())
        self.bar.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.follow()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.follow()

    def showEvent(self, event):
        super().showEvent(event)
        self.follow()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.bar.hide()


def scroll(gap=5):
    area = Scroll(gap)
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
        self.area, content = scroll(1)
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
        self.headings, self.rows, self.groups = {}, {}, []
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
        self.theme = Button("Settings", theme, "icon", "tune")
        foot.addWidget(self.theme)
        self.previewing = False
        self.paths = []
        self.sync()

    def sync(self):
        """Show one row for each tool there is now. Extensions come and go."""
        for row in (*self.rows.values(), *self.headings.values()):
            self.content_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.headings, self.rows = {}, {}
        found = groups()
        more = any(group[1] == OTHERS for group in found)
        self.groups = [*found, (OTHERS if more else "Add extensions", OTHERS,
                                "Add more, update or remove" if more else "Tools made by others", "extension", ())]
        for name, section, detail, symbol, ops in self.groups:
            if section not in self.headings:
                self.headings[section] = heading = label(section)
                self.place(heading)
            self.rows[name] = row = Button(name, lambda key=name: self.open_row(key), "row", symbol, detail)
            if name == "QR code":
                row.setAccessibleName("Create QR code")
            self.place(row)
        self.apply_density(getattr(self, "density", DEFAULT_DENSITY))
        self.filter("All")

    def place(self, widget):
        self.content_layout.insertWidget(self.content_layout.indexOf(self.empty), widget)

    def apply_density(self,d):
        self.density=d
        self.layout().setContentsMargins(d.outer,d.outer,d.outer,d.outer)
        self.layout().setSpacing(d.gap_y)
        self.filters_layout.setSpacing(d.tight_x)
        self.content_layout.setSpacing(d.tight_y)
        self.grid_layout.setHorizontalSpacing(d.gap_x);self.grid_layout.setVerticalSpacing(d.gap_y)
        self.foot_layout.setSpacing(d.gap_x)
        for heading in (self.quick,*self.headings.values()):
            heading.setFixedHeight(d.heading);heading.setIndent(d.inner+6)
        for row in self.rows.values(): row.set_density(d)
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
        for name, section, detail, symbol, ops in self.groups:
            row = self.rows[name]
            options = []
            if section == OTHERS and not ops and (query or not self.paths) and not self.previewing and all(
                    word in "add extensions plugins install more tools workflows" for word in query):
                options.append((MANAGE, ""))
            if name == "QR code" and not ops and not self.paths and all(
                    word in "qr code create make generate link url text" for word in query):
                options.append((QR, ""))
            for key in ops:
                spec = TOOLS[key]
                if not fits(spec, self.paths):
                    continue
                base = " ".join((name, section, spec.label, key, *mode_for(key)[::2])).lower()
                if all(word in base for word in query):
                    options.append((key, ""))
                    continue
                for value in spec.choices:
                    exact_labels = [title for title, op, preset in PRESETS if op == key and preset == value]
                    words = " ".join((base, value, option_text(value, f"{key}.{spec.option}"), *exact_labels)).lower()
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
                if op in (QR, MANAGE):
                    continue
                missing = TOOLS[op].missing()
                action = next((title for title, key, preset in PRESETS if key == op and preset == value),
                              TOOLS[op].label + " · " + option_text(value, f"{op}.{TOOLS[op].option}") if value else TOOLS[op].label)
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


class Edges(QWidget):
    """Fade the modes that continue past either side of the dial."""

    def __init__(self, dial):
        super().__init__(dial)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.left = self.right = False

    def paintEvent(self, event):
        solid = QColor(self.window().colors["surface"])
        clear = QColor(solid)
        clear.setAlpha(0)
        w, h = self.width(), self.height()
        with QPainter(self) as p:
            for shown, edge, inner in ((self.left, 0, 40), (self.right, w, w-40)):
                if shown:
                    shade = QLinearGradient(edge, 0, inner, 0)
                    shade.setColorAt(0, solid)
                    shade.setColorAt(1, clear)
                    p.fillRect(min(edge, inner), 0, 40, h, shade)


class Dial(QWidget):
    """Keep the chosen mode in the middle when there is more to either side. The wheel, the arrows and a click reach the rest."""

    def __init__(self, choose):
        super().__init__()
        self.setFixedHeight(68)
        self.modes = {}
        self.current = ""
        self.visible_keys = []
        self.turned = 0
        self.choose = choose
        self.edges = Edges(self)
        self.sync()

    def sync(self):
        for key in [key for key in self.modes if "/" in key]:
            old = self.modes.pop(key)
            old.hide()
            old.deleteLater()
        self.visible_keys = [key for key in self.visible_keys if key in TOOLS]
        for key in (*MODES, *(key for key in TOOLS if "/" in key)):
            if key in self.modes:
                continue
            text, symbol, _ = mode_for(key)
            button = Button(text, lambda op=key: self.choose(op, focus=False), "mode", symbol)
            button.setAccessibleName(TOOLS[key].label)
            button.setToolTip(TOOLS[key].label)
            button.setParent(self)
            button.setCheckable(True)
            button.step.connect(self.step)
            button.hide()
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
        if self.current not in self.visible_keys:
            return
        total = len(self.visible_keys)*76
        start = (self.width()-76)//2 - self.visible_keys.index(self.current)*76
        room = self.width()-total
        start = max(min(room, 0), min(start, max(room, 0)))
        for index, key in enumerate(self.visible_keys):
            self.modes[key].move(start+76*index, 0)
        self.edges.left, self.edges.right = start < 0, start+total > self.width()
        self.edges.setGeometry(self.rect())
        self.edges.raise_()
        self.edges.update()

    def resizeEvent(self, event):
        self.position()

    def wheelEvent(self, event):
        delta = event.angleDelta()
        self.turned += delta.y() or delta.x()
        if abs(self.turned) >= 120:
            self.step(-1 if self.turned > 0 else 1, focus=False)
            self.turned = 0
        event.accept()

    def step(self, delta, focus=True):
        index = self.visible_keys.index(self.current) + delta
        if 0 <= index < len(self.visible_keys):
            button = self.modes[self.visible_keys[index]]
            if focus:
                button.setFocus(Qt.TabFocusReason)
            button.click()
