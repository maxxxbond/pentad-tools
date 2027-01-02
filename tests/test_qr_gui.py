"""Exercise the editor with actual QProcess and native QR encoder/decoder."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.qr_dialog import QrDialog
except ImportError:
    QrDialog = None


@unittest.skipUnless(QrDialog, "Needs PySide6 Essentials")
class QRGui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["qr-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.w = QrDialog()
        self.w.show()
        self.addCleanup(self.cleanup)

    def wait(self, condition, milliseconds=5000):
        for _ in range(milliseconds // 20):
            if condition():
                return
            QTest.qWait(20)
        self.assertTrue(condition(), self.w.status.text())

    def cleanup(self):
        self.w.close()
        self.wait(lambda: self.w.job is None, 8000)
        self.w.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    @unittest.skipUnless(shutil.which("qrencode") and shutil.which("zbarimg"), "Needs native QR tools")
    def test_theme_preview_and_save_real_files(self):
        text = "-Привіт fixture\nhttps://example.com/qr"
        self.w.source.setPlainText(text)
        self.wait(lambda: self.w.rendered is not None)
        original = self.w.matrix
        self.assertTrue(self.w.preview.renderer().isValid())
        for theme in ("glacier", "berry", "amber"):
            self.w.theme.setCurrentText(theme)
            self.assertFalse(self.w.save.isEnabled())
            self.wait(lambda: self.w.rendered is not None)
            self.assertEqual(self.w.matrix, original)
            self.assertEqual(self.w.preview.renderer().aspectRatioMode(), Qt.AspectRatioMode.KeepAspectRatio)
            with tempfile.TemporaryDirectory() as d:
                for fmt in ("PNG", "SVG"):
                    path = Path(d) / ("Unicode фото." + fmt.lower())
                    self.assertTrue(self.w.export_to(path, fmt, 16))
                    self.wait(lambda: self.w.job is None)
                    self.assertTrue(path.is_file())
                    if fmt == "PNG":
                        decoded = subprocess.run(["zbarimg", "--quiet", "--raw", str(path)], capture_output=True, timeout=5, check=True)
                        self.assertEqual(decoded.stdout.rstrip(b"\n"), text.encode())
                    else:
                        self.assertTrue(path.read_text().startswith("<svg "))
                self.assertEqual(self.w.status.text(), "QR image saved.")

    @unittest.skipUnless(shutil.which("qrencode"), "Needs native encoder")
    def test_changed_text_clears_stale_preview_and_rejects_oversize(self):
        self.w.source.setPlainText("old fixture")
        self.wait(lambda: self.w.rendered is not None)
        self.w.source.setPlainText("😀" * 1025)
        self.assertFalse(self.w.save.isEnabled())
        self.assertFalse(self.w.preview.isVisible())
        self.assertIn("4 KiB", self.w.status.text())
        self.assertFalse(self.w.timer.isActive())
        self.w.source.setPlainText("new fixture")
        self.wait(lambda: self.w.rendered is not None)
        self.assertEqual(self.w.matrix_text, "new fixture")
        self.w.resize(310, 340)
        QTest.qWait(20)
        self.assertGreaterEqual(self.w.width(), 310)
        self.w.source.clear()
        self.assertFalse(self.w.save.isEnabled())

    def test_empty_source_no_process_and_accessibility(self):
        QTest.qWait(350)
        self.assertIsNone(self.w.job)
        self.assertFalse(self.w.save.isEnabled())
        self.assertTrue(self.w.source.accessibleName())
        self.assertTrue(self.w.format.accessibleName())
        self.assertTrue(all(x.accessibleName() for x in self.w.inks.values()))
