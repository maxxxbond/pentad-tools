import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import unittest

try:
    from PySide6.QtCore import QEvent, QEventLoop, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.gui import Window
except ImportError:
    Window = None


@unittest.skipUnless(Window, "Install PySide6-Essentials for the GUI smoke tests")
class Gui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["pentad-tools-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.w = Window()
        self.w.show()
        QTest.qWait(20)
        self.addCleanup(self.dispose_window)

    def dispose_window(self):
        self.w.close()
        self.w.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def select(self, name):
        self.w.choose(name)

    def click_run(self):
        result = []
        loop = QEventLoop()

        def receive(response):
            result.append(response)
            loop.quit()

        self.w.finished.connect(receive)
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(15000)
        QTest.mouseClick(self.w.run, Qt.MouseButton.LeftButton)
        if not result:
            loop.exec()
        timer.stop()
        self.w.finished.disconnect(receive)
        self.assertTrue(result, "no job completion")
        return result[0]

    def test_enter_selects_preset_and_never_implicitly_runs(self):
        src = self.root / "file.txt"
        src.write_text("demo")
        self.w.add_files([src])
        field = self.w.catalog.search
        QTest.keyClicks(field, "sha512")
        QTest.keyClick(field, Qt.Key_Return)
        self.assertEqual(self.w.value, "sha512")
        self.assertIsNone(self.w.job)
        QTest.keyClick(self.w.options[1], Qt.Key_Right)
        self.assertEqual(self.w.value, "blake2b")
        self.assertTrue(self.w.options[2].isChecked())
        self.assertIsNone(self.w.job)

    def test_visible_action_names_select_the_same_preset_without_running(self):
        for text, operation, value in (
            ("To JPG", "image.convert", "jpg"),
            ("To WebP", "image.convert", "webp"),
            ("Resize to 1920", "image.resize", "1920"),
            ("To MP3", "media.audio", "mp3"),
            ("Rotate Right", "image.rotate", "90"),
            ("SHA-512", "checksum", "sha512"),
            ("50%", "image.resize", "50%"),
            ("Make GIF", "media.gif", "480"),
            ("Read text", "image.ocr", ""),
            ("PDF to text", "pdf.text", ""),
        ):
            with self.subTest(text=text):
                self.w.go_back()
                field = self.w.catalog.search
                field.setText(text)
                self.assertIn(operation, self.w.catalog.targets.values())
                QTest.keyClick(field, Qt.Key_Return)
                self.assertEqual(self.w.operation, operation)
                self.assertEqual(self.w.value, value)
                self.assertIsNone(self.w.job)

        self.w.go_back()
        field = self.w.catalog.search
        field.setText("JPG PNG")
        self.assertFalse(self.w.catalog.targets)
        src = self.root / "file.txt"
        src.write_text("demo")
        self.w.add_files([src])
        field.setText("To JPG")
        self.assertFalse(self.w.catalog.targets)
        QTest.keyClick(field, Qt.Key_Return)
        self.assertIsNone(self.w.job)

    def test_long_selection_and_rejected_invalid_bytes(self):
        paths = [self.root / str(i) for i in range(101)]
        self.assertFalse(self.w.add_files(paths))
        self.assertIn("Too many", self.w.notice.text())
        self.assertFalse(self.w.add_files([os.fsdecode(b"\xff")]))
        self.assertEqual(self.w.inputs.count(), 0)
        self.assertIsNone(self.w.job)

    def test_theme_repaints_fallback_file_glyph_but_preserves_thumbnail(self):
        from collections import Counter
        from PySide6.QtGui import QImage

        self.w.use_theme("dark")
        picture = self.root / "sample.png"
        image = QImage(32, 30, QImage.Format_RGB32)
        image.fill(0xffec5847)
        self.assertTrue(image.save(str(picture)))
        document = self.root / "note.txt"
        document.write_text("demo")
        self.w.add_files([picture, document])

        def dominant_color(row):
            image = self.w.inputs.item(row).icon().pixmap(32, 32).toImage()
            pixels = Counter(image.pixelColor(x, y).name()
                             for x in range(image.width()) for y in range(image.height())
                             if image.pixelColor(x, y).alpha() > 200)
            return pixels.most_common(1)[0][0]

        picture_color = dominant_color(0)
        self.assertEqual(dominant_color(1), self.w.colors["textMuted"].lower())
        self.w.use_theme("light")
        self.assertEqual(dominant_color(1), self.w.colors["textMuted"].lower())
        self.assertEqual(dominant_color(0), picture_color)
        self.w.use_theme("dark")
        self.assertEqual(dominant_color(1), self.w.colors["textMuted"].lower())
        self.assertEqual(dominant_color(0), picture_color)

    def test_search_navigation_and_action_dial(self):
        field = self.w.catalog.search
        QTest.keyClicks(field, "no match")
        self.assertTrue(self.w.catalog.empty.isVisible())
        QTest.keyClick(field, Qt.Key_Escape)
        QTest.keyClicks(field, "resize")
        QTest.keyClick(field, Qt.Key_Down)
        QTest.keyClick(field, Qt.Key_Return)
        self.assertEqual(self.w.operation, "image.resize")
        dial = self.w.dial
        QTest.keyClick(dial.modes["image.resize"], Qt.Key_Right)
        self.assertEqual(self.w.operation, "image.rotate")
        QTest.keyClick(self.w.options[2], Qt.Key_Space)
        self.assertEqual(self.w.value, "270")
        QTest.keyClick(self.w.options[2], Qt.Key_Escape)
        self.assertTrue(self.w.catalog.isVisible())
        self.assertIsNone(self.w.job)

    def test_picker_cancel_and_atomic_invalid_selection(self):
        from unittest.mock import patch

        good = self.root / "<b> & #?.txt"
        good.write_text("test")
        with patch("pentad_tools.gui.QFileDialog.getOpenFileNames", return_value=([], "")):
            self.w.catalog.landing.click()
        self.assertFalse(self.w.add_files([good, self.root]))
        self.assertTrue(self.w.notice.isVisible())
        self.assertEqual(self.w.inputs.count(), 0)
        self.assertTrue(self.w.add_files([good]))
        self.assertEqual(self.w.inputs.item(0).text(), good.name)
        self.assertEqual(list(self.w.catalog.targets.values()), ["checksum"])
        self.assertIsNone(self.w.job)

    def test_copy_only_local_drop_and_preset(self):
        from PySide6.QtCore import QMimeData, QPoint, QPointF, QUrl
        from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
        from pentad_tools.gui import local_drop
        from test_standalone import png_bytes

        src = self.root / "літо #?%  .PNG"
        src.write_bytes(png_bytes())
        local = QUrl.fromLocalFile(str(src))
        mime = QMimeData()
        for bad in ("file://other/fixture/a", "file:///fixture/%ff", "https://example.invalid/a",
                    "file:///fixture/name#fragment", "file:///fixture/a?query", "file:relative"):
            mime.setUrls([local, QUrl(bad)])
            self.assertEqual(local_drop(mime), [], bad)
        mime.setUrls([local])
        self.assertEqual(local_drop(mime), [str(src)])

        def enter(actions):
            event = QDragEnterEvent(QPoint(15, 15), actions, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(self.w, event)
            return event.isAccepted()

        self.assertFalse(enter(Qt.MoveAction))
        self.w.catalog.search.setText("pdf")
        self.assertTrue(enter(Qt.CopyAction))
        self.assertEqual(self.w.inputs.count(), 0)
        self.assertNotIn("PDF tools", self.w.catalog.targets)
        self.app.sendEvent(self.w, QDragLeaveEvent())
        self.assertEqual(self.w.catalog.search.text(), "pdf")
        self.assertIn("PDF tools", self.w.catalog.targets)
        self.assertEqual(self.w.inputs.count(), 0)
        self.assertTrue(enter(Qt.CopyAction | Qt.MoveAction))
        QTest.qWait(20)
        target = self.w.catalog.tiles[0] if shutil.which("magick") else self.w.catalog.rows["Checksum"]
        point = target.mapTo(self.w, target.rect().center())
        drop = QDropEvent(QPointF(point), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.app.sendEvent(self.w, drop)
        self.assertTrue(drop.isAccepted())
        self.assertEqual(drop.dropAction(), Qt.CopyAction)
        self.assertEqual(self.w.paths(), [src])
        if shutil.which("magick"):
            self.assertEqual((self.w.operation, self.w.value), ("image.convert", "webp"))
        self.assertIsNone(self.w.job)
        self.assertEqual(list(self.root.iterdir()), [src])

    def test_stale_file_error_then_recover_and_clear_result(self):
        src = self.root / "naïve #?.txt"
        src.write_bytes(b"first")
        self.w.add_files([src])
        self.w.catalog.rows["Checksum"].click()
        src.unlink()
        self.assertFalse(self.click_run()["ok"])
        self.assertTrue(self.w.state.isVisible())
        self.assertFalse(self.w.openDir.isVisible())
        src.write_bytes(b"second")
        self.assertTrue(self.click_run()["ok"])
        self.assertIn(hashlib.sha256(b"second").hexdigest(), self.w.result.toPlainText())
        self.w.options[1].click()
        self.assertFalse(self.w.result.isVisible())
        self.assertEqual(self.w.value, "sha512")
        self.w.clear.click()
        self.assertFalse(self.w.run.isEnabled())

    def test_catalog_coverage_filters_theme_and_narrow_width(self):
        from pentad_tools.catalog import TOOLS
        from pentad_tools.panel import GROUPS, MODES
        from pentad_tools.appearance import family

        self.assertEqual(set(MODES), set(TOOLS))
        self.assertEqual({key for group in GROUPS for key in group[-1]}, set(TOOLS))
        self.assertEqual(family(), "Geist")
        for width in (320, 360, 390, 720):
            self.w.resize(width, 540)
            for theme in ("light", "dark"):
                self.w.use_theme(theme)
                catalog = self.w.catalog
                catalog.filters["Documents"].click()
                QTest.qWait(10)
                self.assertEqual(list(catalog.targets), ["PDF tools"])
                self.assertEqual(self.w.width(), width)
                self.assertEqual(catalog.area.horizontalScrollBar().maximum(), 0)
                for chip in catalog.filters.values():
                    self.assertTrue(chip.accessibleName())
                    self.assertGreater(chip.width(), 30)
                self.assertEqual(self.w.grab().toImage().pixelColor(0, 0).name(),
                                 self.w.colors["surface"].lower())
                catalog.filters["All"].click()

    def test_manual_run_only_then_handle_real_result(self):
        self.select("checksum")
        src = self.root / "input.txt"
        src.write_text("demo")
        self.w.add_files([src, src])
        self.assertEqual(self.w.inputs.count(), 1)
        self.assertIsNone(self.w.job)
        self.assertTrue(self.w.run.isEnabled())
        r = self.click_run()
        self.assertTrue(r["ok"], r)
        self.assertIn(hashlib.sha256(b"demo").hexdigest(), self.w.result.toPlainText())
        self.w.inputs.selectAll()
        QTest.mouseClick(self.w.remove, Qt.MouseButton.LeftButton)
        self.assertFalse(self.w.run.isEnabled())
        self.assertEqual(self.w.inputs.count(), 0)

    @unittest.skipUnless(shutil.which("magick"), "Requires ImageMagick")
    def test_gui_creates_real_webp_and_preserves_input(self):
        from test_standalone import png_bytes

        initial = png_bytes()
        src = self.root / "світлина.png"
        src.write_bytes(initial)
        self.select("image.convert")
        self.w.add_files([src])
        self.w.options[2].click()
        self.assertFalse((self.root / "світлина.webp").exists())
        r = self.click_run()
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.root / "світлина.webp").read_bytes()[8:12], b"WEBP")
        self.assertEqual(src.read_bytes(), initial)

    def test_keyboard_reorder_and_same_name_inputs(self):
        for folder in ("One", "Two"):
            (self.root / folder).mkdir()
            (self.root / folder / "scan.pdf").write_bytes(b"fixture")
        self.select("pdf.merge")
        self.w.add_files([self.root / "One/scan.pdf", self.root / "Two/scan.pdf"])
        self.assertNotEqual(self.w.inputs.item(0).text(), self.w.inputs.item(1).text())
        self.w.inputs.setCurrentRow(1)
        self.w.inputs.setFocus()
        QTest.keyClick(self.w.inputs, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
        self.assertIn("Two", self.w.inputs.item(0).text())
        self.assertIsNone(self.w.job)

    def test_cancel_stops_real_helper_and_does_not_publish(self):
        from unittest.mock import patch
        from time import monotonic

        marker = self.root / "started"
        tool = self.root / "magick"
        tool.write_text('#!/bin/sh\nprintf 1 > "$TEST_BACKEND_MARKER"\nexec sleep 30\n')
        tool.chmod(0o700)
        source = self.root / "test.ppm"
        source.write_bytes(b"P6\n1 1\n255\nabc")
        with patch.dict(
            os.environ,
            PATH=str(self.root) + os.pathsep + os.environ.get("PATH", ""),
            TEST_BACKEND_MARKER=str(marker),
        ):
            self.select("image.convert")
            self.w.add_files([source])
            out = []
            self.w.finished.connect(out.append)
            QTest.mouseClick(self.w.run, Qt.MouseButton.LeftButton)
            until = monotonic() + 3
            while not marker.exists() and monotonic() < until:
                QTest.qWait(15)
            self.assertTrue(marker.exists())
            QTest.mouseClick(self.w.cancel, Qt.MouseButton.LeftButton)
            until = monotonic() + 4
            while not out and monotonic() < until:
                QTest.qWait(15)
            self.assertTrue(out and out[0].get("cancelled"), out)
            self.assertFalse((self.root / "test.jpg").exists())
            self.assertFalse(any(self.root.glob(".pentad-tool-*")))

    def test_missing_dependency_and_mixed_state(self):
        from unittest.mock import patch

        self.select("pdf.merge")
        self.assertFalse(self.w.run.isEnabled())
        with patch("pentad_tools.catalog.which", return_value=None):
            self.w.refresh()
            self.assertIn("qpdf", self.w.state.text())
            self.assertFalse(self.w.run.isEnabled())


if __name__ == "__main__":
    unittest.main()
