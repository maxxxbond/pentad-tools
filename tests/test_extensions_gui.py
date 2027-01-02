import unittest

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.gui import Window
except ImportError:
    Window = None

from pentad_tools.catalog import TOOLS
from pentad_tools.extensions import sandbox, store
from test_extensions import Case, manifest

LEFT = Qt.MouseButton.LeftButton


def until(ready, seconds=20):
    for _ in range(seconds * 50):
        if ready():
            return True
        QTest.qWait(20)
    return False


@unittest.skipUnless(Window, "Install PySide6-Essentials for the GUI tests")
class Panel(Case):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["pentad-tools-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def open(self):
        self.w = Window()
        self.w.show()
        self.addCleanup(self.close_window)
        QTest.qWait(20)
        return self.w

    def close_window(self):
        self.w.close()
        self.w.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def press(self, text, where=None):
        from pentad_tools.appearance import Button
        QTest.qWait(10)
        button = next(b for b in (where or self.w).findChildren(Button) if b.text() == text and b.isVisible())
        QTest.mouseClick(button, LEFT)

    def run_tool_here(self):
        answers = []
        self.w.finished.connect(answers.append)
        QTest.mouseClick(self.w.run, LEFT)
        self.assertTrue(until(lambda: answers and not self.w.job), "no completion")
        return answers[0]

    def test_looking_comes_before_installing(self):
        w = self.open()
        self.press("Add extensions")
        self.assertEqual(w.title.text(), "Extensions")
        page = w.manager
        page.link.setText(str(self.package(manifest(network=True))))
        QTest.keyClick(page.link, Qt.Key.Key_Return)
        self.assertTrue(until(lambda: page.review))
        self.assertEqual(store.installed(), [])
        from PySide6.QtWidgets import QLabel
        words = " ".join(item.text() for item in page.review.findChildren(QLabel))
        self.assertIn("Shout 1.0.0", words)
        self.assertIn("internet", words)
        self.press("Cancel", page)
        self.assertEqual(store.installed(), [])
        QTest.mouseClick(page.look_button, LEFT)
        self.assertTrue(until(lambda: page.review))
        self.press("Install", page)
        self.assertIn("Shout", w.catalog.rows)
        self.assertIn("ada.shout/loud", w.dial.modes)
        self.assertIsNone(page.review)

    def test_switching_on_shows_what_it_can_do(self):
        self.install()
        w = self.open()
        w.manage()
        page = w.manager
        self.press("Shout", page.list)
        self.assertNotIn("Shout", w.catalog.rows)
        self.assertNotIn("ada.shout/loud", TOOLS)
        self.press("Shout", page.list)
        self.assertFalse(store.get("ada.shout").on)
        self.press("Switch on", page.review)
        self.assertTrue(store.get("ada.shout").on)
        self.assertIn("Shout", w.catalog.rows)
        self.press("Remove", page.list)
        self.assertTrue(store.installed())
        self.press("Remove it?", page.list)
        self.assertEqual(store.installed(), [])
        QTest.keyClick(w, Qt.Key.Key_Escape)
        self.assertTrue(w.catalog.isVisible())

    def test_bad_link_says_why(self):
        w = self.open()
        w.manage()
        w.manager.link.setText("http://example.org/x")
        w.manager.look()
        self.assertTrue(until(lambda: not w.manager.busy))
        self.assertIn("https://", w.manager.state.text())

    def test_an_open_panel_sees_what_the_command_line_installed(self):
        w = self.open()
        self.install()
        w.hide()
        w.show()
        self.assertIn("Shout", w.catalog.rows)

    @unittest.skipUnless(sandbox.works(), "Needs bubblewrap")
    def test_results_go_on_and_become_a_workflow(self):
        self.install()
        w = self.open()
        w.add_files([self.note()])
        w.choose("ada.shout/loud")
        self.assertTrue(w.run.isEnabled())
        self.assertTrue(self.run_tool_here()["ok"])
        self.assertTrue(w.use.isVisible())
        self.assertFalse(w.keep.isVisible())
        QTest.mouseClick(w.use, LEFT)
        self.assertEqual([p.name for p in w.paths()], ["a loud.txt"])
        w.choose("checksum")
        self.assertTrue(self.run_tool_here()["ok"])
        self.assertTrue(w.keep.isVisible())
        QTest.mouseClick(w.keep, LEFT)
        QTest.keyClicks(w.title_edit, "Loud sum")
        QTest.keyClick(w.title_edit, Qt.Key.Key_Return)
        self.assertIn("Loud sum", w.catalog.rows)
        op = next(key for key, tool in TOOLS.items() if getattr(tool, "steps", ()))
        self.assertEqual([step[0] for step in TOOLS[op].steps], ["ada.shout/loud", "checksum"])
        # The saved workflow does the same again, on a new file.
        w.go_back()
        w.inputs.clear()
        w.add_files([self.note("b.txt")])
        w.choose(op)
        answer = self.run_tool_here()
        self.assertTrue(answer["ok"], answer)
        self.assertIn("b loud.txt", answer["text"])

    @unittest.skipUnless(sandbox.works(), "Needs bubblewrap")
    def test_other_files_start_over(self):
        self.install()
        w = self.open()
        w.add_files([self.note()])
        w.choose("ada.shout/loud")
        self.run_tool_here()
        w.go_back()
        w.inputs.clear()
        w.add_files([self.note("c.txt")])
        w.choose("checksum")
        self.run_tool_here()
        self.assertFalse(w.keep.isVisible())

    @unittest.skipUnless(sandbox.works(), "Needs bubblewrap")
    def test_a_tool_can_start_from_a_text(self):
        data = manifest()
        data["pentadTools"]["actions"] = [{"id": "say", "title": "Say", "input": "text", "output": "text"}]
        self.install(data, "import json,sys\nprint(json.dumps({'ok':True,'text':json.load(sys.stdin)['text'][::-1]}))")
        w = self.open()
        w.choose("ada.shout/say")
        self.assertTrue(w.source.isVisible())
        self.assertFalse(w.run.isEnabled())
        w.source.setPlainText("abc")
        self.assertTrue(w.run.isEnabled())
        self.run_tool_here()
        self.assertEqual(w.result.toPlainText(), "cba")
        QTest.mouseClick(w.use, LEFT)
        w.choose("ada.shout/say")
        self.assertEqual(w.source.toPlainText(), "cba")
        self.assertTrue(self.run_tool_here()["ok"])
        self.assertTrue(w.keep.isVisible())


if __name__ == "__main__":
    unittest.main()
