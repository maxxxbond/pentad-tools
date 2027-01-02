import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import unittest

try:
    from PySide6.QtCore import QEvent, QEventLoop, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit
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
            ("Rotate Right image", "image.rotate", "90"),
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
        self.assertIn("No files were added", self.w.notice.text())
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
        self.assertEqual(list(self.w.catalog.targets.values()), ["archive.create", "checksum"])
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

        shown = {spec.id for spec in TOOLS.values() if spec.gui}
        self.assertEqual(set(MODES), shown)
        self.assertEqual({key for group in GROUPS for key in group[-1]}, shown)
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


    @unittest.skipUnless(shutil.which("qpdf"), "Requires qpdf")
    def test_pdf_password_masked_cleared_after_dispatch_and_failure(self):
        from test_standalone import pdf_bytes
        initial=pdf_bytes("PDF fixture")
        src=self.root / "source.pdf"
        src.write_bytes(initial)
        self.select("pdf.lock")
        self.w.add_files([src])
        field=self.w.form.controls["password"]
        self.assertEqual(field.echoMode(),QLineEdit.EchoMode.Password)
        self.assertFalse(self.w.run.isEnabled())
        password="  -synthetic Київ💙  "
        field.setText(password)
        self.assertFalse(self.w.run.isEnabled())
        confirm = self.w.form.confirmation
        self.assertEqual(confirm.echoMode(), QLineEdit.EchoMode.Password)
        confirm.setText("mismatch")
        self.assertFalse(self.w.run.isEnabled())
        self.assertIsNone(self.w.job)
        confirm.setText(password)
        self.assertTrue(self.w.run.isEnabled())
        result=self.click_run()
        self.assertTrue(result["ok"],result)
        self.assertEqual(field.text(),"")
        self.assertEqual(confirm.text(),"")
        self.assertNotIn(password,self.w.state.text())
        locked=self.root / result["outputs"][0]["name"]
        self.w.inputs.clear()
        self.select("pdf.unlock")
        self.w.add_files([locked])
        field=self.w.form.controls["password"]
        field.setText("wrong-fixture")
        result=self.click_run()
        self.assertFalse(result["ok"])
        self.assertEqual(field.text(),"")
        self.assertNotIn("wrong-fixture",self.w.state.text())
        field.setText(password)
        result=self.click_run()
        self.assertTrue(result["ok"],result)
        self.assertEqual(field.text(),"")
        self.assertEqual(src.read_bytes(),initial)

    def test_oversize_file_drop_is_atomic_and_keeps_existing_result(self):
        from pentad_tools.catalog import TOOLS
        limit = max(spec.maximum for spec in TOOLS.values() if spec.gui)
        self.select("checksum")
        original = self.root / "existing.txt"
        original.write_bytes(b"fixture")
        self.w.add_files([original])
        result = self.click_run()
        self.assertTrue(result["ok"])
        before = self.w.result.toPlainText()
        self.assertTrue(self.w.result.isVisible())
        paths = [self.root / f"input-{i}.txt" for i in range(limit)]
        for path in paths:
            path.write_bytes(b"fixture")
        self.assertFalse(self.w.add_files([str(p) for p in paths]))
        self.assertEqual(self.w.inputs.count(), 1)
        self.assertEqual(self.w.inputs.item(0).text(), "existing.txt")
        self.assertIn(f"Up to {limit}", self.w.notice.text())
        self.assertIn("No files were added", self.w.notice.text())
        self.assertTrue(self.w.result.isVisible())
        self.assertEqual(self.w.result.toPlainText(), before)
        self.assertIsNone(self.w.job)
        self.assertTrue(self.w.run.isEnabled())
        # Files already listed do not consume the budget.
        self.w.add_files([original, *paths[:-1], paths[0]])
        self.assertEqual(self.w.inputs.count(), limit)
        self.assertTrue(self.w.run.isEnabled())
        self.w.add_files([paths[-1]])
        self.assertEqual(self.w.inputs.count(), limit)
        self.w.inputs.setCurrentRow(0)
        self.w.remove_files()
        self.assertEqual(self.w.inputs.count(), limit - 1)
        self.w.add_files([paths[-1]])
        self.assertEqual(self.w.inputs.count(), limit)
        self.assertEqual(self.w.inputs.item(limit - 1).text(), paths[-1].name)
        self.select("pdf.lock")
        self.assertEqual(self.w.inputs.count(), limit)
        self.assertFalse(self.w.run.isEnabled())
        self.select("checksum")
        self.assertTrue(self.w.run.isEnabled())

    def test_oversize_empty_drop_leaves_list_empty(self):
        from pentad_tools.catalog import TOOLS
        limit = max(spec.maximum for spec in TOOLS.values() if spec.gui)
        paths = [self.root / f"input-{i}.txt" for i in range(limit + 1)]
        for path in paths:
            path.write_bytes(b"fixture")
        self.select("checksum")
        self.w.add_files(paths)
        self.assertEqual(self.w.inputs.count(), 0)
        self.assertFalse(self.w.run.isEnabled())
        self.assertIn("No files were added", self.w.notice.text())
        self.w.add_files(paths[:limit])
        self.assertEqual(self.w.inputs.count(), limit)
        self.assertTrue(self.w.run.isEnabled())

    def test_archive_zip_form_without_native_backend_and_optional_secret(self):
        from unittest.mock import patch
        source=self.root/"selected.txt"
        source.write_bytes(b"fixture")
        with patch("pentad_tools.catalog.which", return_value=None):
            self.select("archive.create")
            self.w.add_files([source])
            self.assertTrue(self.w.run.isEnabled())
            self.w.option.setCurrentText("7z")
            self.assertFalse(self.w.run.isEnabled())
            self.assertIn("7z",self.w.state.text())
            self.w.option.setCurrentText("tar.zst")
            self.assertFalse(self.w.run.isEnabled())
            self.w.option.setCurrentText("zip")
            self.assertTrue(self.w.run.isEnabled())
            result=self.click_run()
            self.assertTrue(result["ok"],result)
            packed=self.root/result["outputs"][0]["name"]
            self.w.inputs.clear()
            self.select("archive.extract")
            self.w.add_files([packed])
            field=self.w.form.controls["password"]
            self.assertEqual(field.echoMode(),QLineEdit.EchoMode.Password)
            self.assertTrue(self.w.run.isEnabled())
            field.setText("optional fixture")
            result=self.click_run()
            self.assertTrue(result["ok"],result)
            self.assertEqual(field.text(),"")
            self.assertNotIn("optional fixture",self.w.state.text())
            folder=self.root/result["outputs"][0]["name"]
            self.assertEqual((folder/source.name).read_bytes(),b"fixture")

    def test_combined_main_window_qr_entry_is_accessible(self):
        from unittest.mock import patch
        self.w.resize(335, 320)
        QTest.qWait(20)
        self.assertTrue(self.w.qr_button.isVisible())
        self.assertEqual(self.w.qr_button.accessibleName(), "Create QR code")
        with patch("pentad_tools.qr_dialog.QrDialog.exec", return_value=0) as opened:
            QTest.mouseClick(self.w.qr_button, Qt.MouseButton.LeftButton)
            opened.assert_called_once()

    def test_compression_form_uses_owner_format_hint_without_guessing_path(self):
        from unittest.mock import patch
        from pentad_tools.image_formats import COMPRESSION_FORMAT_LABEL
        source = self.root / "displayed-as.svg"
        source.write_bytes(b"fixture")
        with patch("pentad_tools.catalog.which", return_value="/fixture/backend"):
            self.select("image.compress")
            self.w.add_files([source])
            self.assertIn(COMPRESSION_FORMAT_LABEL, self.w.state.text())
            self.assertIn("Choose Convert", self.w.state.text())
            # A displayed suffix is not authoritative: the worker resolves
            # links, and may recognize extensionless content. No hidden file
            # reads, format probe or new action is triggered by discovery.
            self.assertTrue(self.w.run.isEnabled())
            self.assertIsNone(self.w.job)
            self.select("image.convert")
            self.assertEqual(self.w.inputs.count(), 1)
            self.assertTrue(self.w.run.isEnabled())

    def test_media_forms_caption_visibility_and_offline_model_hint(self):
        from unittest.mock import patch
        source=self.root/"synthetic.mp4"
        source.write_bytes(b"fixture")
        with patch("pentad_tools.catalog.which", return_value="/fixture/backend"):
            self.select("media.vertical")
            self.w.add_files([source])
            field=self.w.form.controls["title"]
            self.assertTrue(field.isVisible())
            field.setText("Zürich 100%")
            self.assertTrue(self.w.run.isEnabled())
            self.w.form.controls["marks"].setCurrentText("off")
            self.assertFalse(field.isVisible())
            self.assertTrue(self.w.run.isEnabled())
            self.select("media.subtitles")
            self.assertTrue(self.w.run.isEnabled())
            self.assertIn("already cached",self.w.state.text())
            self.select("media.silence")
            self.assertTrue(self.w.run.isEnabled())
        with patch("pentad_tools.catalog.which", side_effect=lambda c: None if c=="whisper-ctranslate2" else "/fixture/"+c):
            self.w.refresh()
            self.assertFalse(self.w.run.isEnabled())
            self.assertIn("whisper-ctranslate2",self.w.state.text())

    @unittest.skipUnless(
        shutil.which("qrencode") and shutil.which("zbarimg"),
        "Requires native QR encoder/reader",
    )
    def test_barcode_gui_is_read_only_and_returns_text(self):
        import subprocess

        src = self.root / "QR приклад.png"
        payload = "https://example.com/qr-style"
        subprocess.run(
            ["qrencode", "-o", str(src), "-s", "8"], input=payload.encode(), check=True
        )
        before = src.read_bytes()
        self.select("image.barcode")
        self.w.add_files([src])
        self.assertIn("Reads files", self.w.state.text())
        self.assertIsNone(self.w.option)
        self.assertIsNone(self.w.job)
        result = self.click_run()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.w.result.toPlainText(), payload)
        self.assertFalse(self.w.openDir.isVisible())
        self.assertEqual(src.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [src])

    def test_catalog_refresh_probes_dependencies_once_and_live(self):
        from unittest.mock import patch

        src = self.root / "fixture.pdf"
        src.write_bytes(b"fixture")
        self.w.add_files([src])
        with patch(
            "pentad_tools.catalog.which", side_effect=lambda name: "/fixture/" + name
        ) as probes:
            self.select("pdf.compress")
            self.assertEqual(
                probes.call_count, 2
            )  # one qpdf and one gs; option repopulation is silent
            self.assertEqual(self.w.option.currentText(), "ebook")
            self.assertTrue(self.w.run.isEnabled())
            probes.reset_mock()
            self.w.refresh()
            self.assertEqual(probes.call_count, 2)
        with patch("pentad_tools.catalog.which", return_value=None):
            self.w.refresh()
            self.assertFalse(self.w.run.isEnabled())
            self.assertIn("qpdf", self.w.state.text())

    @unittest.skipUnless(shutil.which("magick"), "Requires ImageMagick")
    def test_resize_typed_form_and_real_fit_result(self):
        from test_standalone import png_bytes
        import struct

        src = self.root / "photos.png"
        src.write_bytes(png_bytes(120, 80))
        self.select("image.resize")
        self.w.add_files([src])
        fields = self.w.form.controls
        self.assertTrue(fields["mode"].isVisible())
        self.assertFalse(fields["width"].isVisible())
        fields["mode"].setCurrentText("fit")
        self.assertFalse(self.w.option.isVisible())
        self.assertTrue(fields["width"].isVisible())
        self.assertFalse(self.w.run.isEnabled())
        fields["width"].setText("55")
        fields["height"].setText("61")
        self.assertTrue(self.w.run.isEnabled())
        result = self.click_run()
        self.assertTrue(result["ok"], result)
        image = self.root / result["outputs"][0]["name"]
        self.assertEqual(struct.unpack(">II", image.read_bytes()[16:24]), (55, 37))
        fields["mode"].setCurrentText("side")
        self.assertTrue(self.w.option.isVisible())
        self.assertFalse(fields["width"].isVisible())
        self.w.option.setEditText("73")
        self.assertTrue(self.w.run.isEnabled())
        self.w.option.setEditText("0")
        self.assertFalse(self.w.run.isEnabled())

    @unittest.skipUnless(shutil.which("qpdf"), "Requires qpdf")
    def test_required_page_field_and_current_dependency_availability(self):
        from test_standalone import pdf_bytes

        src = self.root / "first.pdf"
        src.write_bytes(pdf_bytes("PAGE"))
        self.w.add_files([src])
        self.select("pdf.extract")
        field = self.w.form.controls["pages"]
        self.assertFalse(self.w.run.isEnabled())
        field.setText("1")
        self.assertTrue(self.w.run.isEnabled())
        result = self.click_run()
        self.assertTrue(result["ok"], result)
        field.setText("x;--help")
        self.assertFalse(self.w.run.isEnabled())


if __name__ == "__main__":
    unittest.main()
