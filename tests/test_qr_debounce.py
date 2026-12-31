"""Exercise pending preview scheduling through real Qt QProcess lifecycles."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from PySide6.QtCore import QEvent, QProcess
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.qr_dialog import QrDialog
except ImportError:
    QrDialog = None

# A bounded synthetic renderer. The matrix/SVG only exercise UI state, not decoding.
RENDERER = """
import json, sys, time
from pathlib import Path
payload = json.load(sys.stdin)
gate = Path(sys.argv[1])
for _ in range(500):
    if gate.exists():
        break
    time.sleep(.01)
else:
    sys.exit(1)
print(json.dumps(dict(ok=True, matrix=['0'*21]*21,
    svg='<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21"/>')))
"""


@unittest.skipUnless(QrDialog, "Needs PySide6 Essentials")
class QRDebounce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["qr-debounce-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.gate = Path(directory.name) / "release"
        renderer = Path(directory.name) / "renderer.py"
        renderer.write_text(RENDERER, encoding="utf-8")
        replacement = patch("pentad_tools.qr_dialog.qr_argv", return_value=[sys.executable, str(renderer), str(self.gate)])
        replacement.start()
        self.addCleanup(replacement.stop)

        class RecordingDialog(QrDialog):
            def __init__(self):
                self.launches = []
                self.completions = []
                super().__init__()

            def start(self, payload, text):
                self.launches.append((payload["operation"], text, time.monotonic()))
                super().start(payload, text)

            def complete(self, result, error):
                timer_id = self.timer.timerId()
                before = time.monotonic()
                super().complete(result, error)
                self.completions.append((timer_id, self.timer.timerId(), self.job is not None, before))

        self.w = RecordingDialog()
        self.w.show()
        self.addCleanup(self.cleanup)

    def wait(self, condition, milliseconds=5000):
        for _ in range(milliseconds // 10):
            if condition():
                return
            QTest.qWait(10)
        self.assertTrue(condition(), self.w.status.text())

    def cleanup(self):
        self.w.close()
        self.wait(lambda: self.w.job is None, 8000)
        self.w.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def start_busy(self):
        self.w.source.setPlainText("first fixture")
        self.wait(lambda: self.w.job is not None and self.w.job[0].state() == QProcess.ProcessState.Running)
        self.assertEqual(len(self.w.launches), 1)

    def test_expired_debounce_dispatches_latest_once_on_completion(self):
        self.start_busy()
        self.w.source.setPlainText("second fixture")
        QTest.qWait(100)
        self.w.source.setPlainText("latest fixture")
        self.wait(lambda: not self.w.timer.isActive())
        self.assertEqual(len(self.w.launches), 1)
        self.assertFalse(self.w.save.isEnabled())
        self.gate.touch()
        self.wait(lambda: bool(self.w.completions))
        self.assertTrue(self.w.completions[0][2], "Latest preview should dispatch when the busy job ends")
        self.wait(lambda: self.w.rendered is not None)
        self.assertEqual([(op, text) for op, text, _ in self.w.launches], [("preview", "first fixture"), ("preview", "latest fixture")])
        self.assertEqual(self.w.matrix_text, "latest fixture")
        self.assertTrue(self.w.save.isEnabled())

    def test_completion_before_debounce_preserves_running_timer(self):
        self.start_busy()
        # Allow ample scheduling margin on slow CI hosts.
        self.w.timer.setInterval(1000)
        self.w.source.setPlainText("latest fixture")
        self.gate.touch()
        self.wait(lambda: bool(self.w.completions))
        before, after, dispatched, _ = self.w.completions[0]
        self.assertNotEqual(before, -1)
        self.assertEqual(before, after, "Completion must not restart the pending debounce timer")
        self.assertFalse(dispatched)
        self.wait(lambda: self.w.rendered is not None)
        self.assertEqual(len(self.w.launches), 2)
        self.assertEqual(self.w.matrix_text, "latest fixture")

    def test_invalid_input_does_not_restart_timer_after_busy_job(self):
        self.start_busy()
        self.w.source.setPlainText("😀" * 1025)
        self.gate.touch()
        self.wait(lambda: bool(self.w.completions))
        self.assertFalse(self.w.timer.isActive())
        self.assertFalse(self.w.save.isEnabled())
        self.assertIn("4 KiB", self.w.status.text())
        QTest.qWait(350)
        self.assertEqual(len(self.w.launches), 1)

    def test_cancel_stale_job_keeps_only_latest_valid_preview(self):
        self.start_busy()
        self.w.source.setPlainText("latest fixture")
        self.wait(lambda: not self.w.timer.isActive())
        self.w.stop()
        self.gate.touch()
        self.wait(lambda: self.w.rendered is not None)
        self.assertEqual(len(self.w.launches), 2)
        self.assertEqual(self.w.matrix_text, "latest fixture")
        self.assertFalse(self.w.deadline.isActive())
        self.assertFalse(self.w.escalate.isActive())

    def test_close_cancels_busy_job_and_pending_preview(self):
        self.start_busy()
        self.w.source.setPlainText("latest fixture")
        self.wait(lambda: not self.w.timer.isActive())
        self.w.close()
        self.wait(lambda: self.w.job is None)
        self.assertFalse(self.w.isVisible())
        self.assertFalse(self.w.timer.isActive())
        self.assertEqual(len(self.w.launches), 1)

    def test_edit_during_save_never_replays_save(self):
        self.gate.touch()
        self.w.source.setPlainText("original fixture")
        self.wait(lambda: self.w.rendered is not None)
        self.gate.unlink()
        self.assertTrue(self.w.export_to(self.gate.with_suffix(".png"), "PNG", 8))
        self.wait(lambda: self.w.job is not None and self.w.job[0].state() == QProcess.ProcessState.Running)
        self.w.source.setPlainText("next fixture")
        self.wait(lambda: not self.w.timer.isActive())
        self.gate.touch()
        self.wait(lambda: self.w.rendered is not None)
        self.assertEqual([(op, text) for op, text, _ in self.w.launches], [("preview", "original fixture"), ("save", "original fixture"), ("preview", "next fixture")])
        self.assertTrue(self.w.save.isEnabled())
        self.assertEqual(self.w.matrix_text, "next fixture")
