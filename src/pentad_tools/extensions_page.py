"""The page where extensions are added, switched and removed. Nothing installs without a look."""

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QWidget

from .appearance import Button
from .controls import Switch, TextField
from .density import DEFAULT as DEFAULT_DENSITY
from .extensions import store
from .extensions.manifest import ExtensionError
from .panel import box, label, scroll


class Work(QObject):
    """Downloads on a thread of its own, so the panel keeps answering."""

    done = Signal(object, str)

    def start(self, action):
        def go():
            try:
                result, error = action(), ""
            except (ExtensionError, OSError) as problem:
                result, error = None, str(problem) or "Could not read the extension"
            try:
                self.done.emit(result, error)
            except RuntimeError:  # The panel closed meanwhile.
                if hasattr(result, "discard"):
                    result.discard()

        threading.Thread(target=go, daemon=True).start()


def card():
    widget = QWidget()
    widget.setObjectName("sheet")
    widget.setAttribute(Qt.WA_StyledBackground)
    layout = box(widget, 8)
    layout.setContentsMargins(14, 14, 14, 14)
    return widget, layout


class Extensions(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.density = DEFAULT_DENSITY
        self.found = self.agree = None
        self.busy = False
        outer = box(self)
        area, self.content = scroll()
        self.area = area
        self.content.setSpacing(12)
        outer.addWidget(area, 1)
        self.content.addWidget(label("Paste a link to an extension, for example its page on GitHub."))
        line = box(gap=8, horizontal=True)
        self.link = TextField(hint="https://github.com/…")
        self.link.setAccessibleName("Link to an extension")
        self.link.returnPressed.connect(self.look)
        self.look_button = Button("Open", self.look, "quiet")
        self.look_button.setFixedWidth(84)
        line.addWidget(self.link, 1)
        line.addWidget(self.look_button)
        self.content.addLayout(line)
        self.state = label()
        self.content.addWidget(self.state)
        self.review = self.list = None
        self.content.addStretch(1)
        self.say("")
        self.fill()

    # --- Words and cards ----------------------------------------------------

    def say(self, text, role="caption"):
        self.state.setText(text)
        self.state.setProperty("role", role)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.state.setVisible(bool(text))

    def swap(self, old, new):
        """Put `new` where `old` stood, or under the message line."""
        at = self.content.indexOf(old) if old is not None else self.content.indexOf(self.state) + 1
        if old is not None:
            self.content.removeWidget(old)
            old.hide()
            old.deleteLater()
        if new is not None:
            self.content.insertWidget(at, new)
            for button in new.findChildren(Button):
                button.set_density(self.density)
        return new

    def show_review(self, extension, notes, agree, word, came_from=""):
        self.agree = agree
        widget, layout = card()
        layout.addWidget(label(f"{extension.name} {extension.version}", "heading"))
        if came_from:
            layout.addWidget(label(came_from))
        layout.addWidget(label("Adds: " + ", ".join(tool.label for tool in extension.tools), "body"))
        for note in notes:
            layout.addWidget(label("•  " + note, "body"))
        layout.addWidget(label("Add only what you trust."))
        buttons = box(gap=8, horizontal=True)
        self.no = Button("Cancel", self.close_review, "quiet")
        self.yes = Button(word, self.accept, "primary")
        for button in (self.no, self.yes):
            buttons.addWidget(button, 1)
        layout.addLayout(buttons)
        self.review = self.swap(self.review, widget)
        self.area.verticalScrollBar().setValue(0)
        self.no.setFocus(Qt.OtherFocusReason)

    def close_review(self):
        if self.found is not None:
            self.found.discard()
        self.found = self.agree = None
        self.review = self.swap(self.review, None) if self.review is not None else None

    def accept(self):
        agree, self.found = self.agree, None
        name = self.attempt(agree)
        self.close_review()
        if name:
            self.link.clear()
            self.say(f"{name} is ready. Find it in the list of tools.", "success")

    def attempt(self, action):
        try:
            result = action()
        except (ExtensionError, OSError) as error:
            self.say(str(error) or "Could not change the extension", "error")
            result = None
        self.changed.emit()
        self.fill()
        return result

    # --- Getting one --------------------------------------------------------

    def work(self, action, then, text):
        if self.busy:
            return
        self.close_review()
        self.set_busy(True)
        self.say(text)

        def done(result, error):
            self.set_busy(False)
            self.say(error, "error")
            if not error:
                then(result)

        # Kept until the next one starts: a signal needs its sender.
        self.worker = Work(self)
        self.worker.done.connect(done)
        self.worker.start(action)

    def set_busy(self, busy):
        self.busy = busy
        self.look_button.setEnabled(not busy)
        if self.list is not None:
            self.list.setEnabled(not busy)

    def look(self):
        link = self.link.text().strip()
        if link:
            self.work(lambda: store.fetch(link), self.offer, "Downloading…")

    def offer(self, found, word="Install"):
        self.found = found
        self.show_review(found.extension, found.notes(), lambda: store.install(found).name, word,
                         found.source["url"].removeprefix("https://"))

    def update_one(self, entry):
        def then(found):
            if found is None:
                self.say(f"{entry.name} is up to date.")
            else:
                self.offer(found, "Update")

        self.work(lambda: store.update(entry.id), then, "Looking for a newer version…")

    # --- What is installed --------------------------------------------------

    def fill(self):
        widget = QWidget()
        rows = box(widget, 8)
        entries = store.installed()
        for entry in entries:
            rows.addWidget(self.entry(entry))
        if not entries:
            rows.addWidget(label("Nothing installed yet. An extension adds its own tools to the list, "
                                 "and a workflow runs several tools one after another."))
        self.list = self.swap(self.list, widget)

    def entry(self, entry):
        widget, layout = card()
        switch = Switch(entry.name, False, True, entry.on)
        switch.setEnabled(entry.extension is not None)
        switch.clicked.connect(lambda: self.turn(entry, switch))
        layout.addWidget(switch)
        text = entry.error
        if not text:
            missing = list(dict.fromkeys(name for tool in entry.extension.tools for name in tool.missing())) if entry.on else []
            text = ("Changed since you allowed it. Switch it on to look at it again." if entry.changed else
                    "Needs " + ", ".join(missing) + "." if missing else
                    ", ".join(tool.label for tool in entry.extension.tools))
            text = f"{entry.extension.version} · {text}"
        layout.addWidget(label(text, "error" if entry.error else "caption"))
        buttons = box(gap=4, horizontal=True)
        if not entry.own:
            buttons.addWidget(label("Installed in Pentad"), 1)
        else:
            buttons.addStretch(1)
            if entry.url.startswith("https://"):
                buttons.addWidget(Button("Update", lambda: self.update_one(entry), "small"))
            remove = Button("Remove", lambda: self.remove(entry, remove), "small")
            buttons.addWidget(remove)
        layout.addLayout(buttons)
        return widget

    def turn(self, entry, switch):
        self.close_review()
        self.say("")
        if not switch.isChecked():
            self.attempt(lambda: store.switch(entry.id, False))
            return
        # Yes is given to what it can do, not to its name.
        switch.setChecked(False)
        self.show_review(entry.extension, entry.extension.access(),
                         lambda: store.switch(entry.id, True) or entry.name, "Switch on", entry.url.removeprefix("https://"))

    def remove(self, entry, button):
        if button.text() == "Remove":
            button.setText("Remove it?")
            button.setAccessibleName(f"Remove {entry.name} for good")
            button.setFixedWidth(button.fontMetrics().horizontalAdvance(button.text()) + 30)
            return
        self.close_review()
        self.say("")
        self.attempt(lambda: store.remove(entry.id))

    def set_density(self, d):
        self.density = d
        self.content.setSpacing(d.section_gap)
        self.link.set_density(d)
