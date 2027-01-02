"""GNOME shell-owned Qt subprocess baseline (native compositor verified separately)."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from pentad_tools.cli import main, runner_argv

try:
    from PySide6.QtCore import QEvent, QEventLoop, QPointF, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QImage, QMouseEvent
    from PySide6.QtWidgets import QApplication
    from pentad_tools.gui import Window, panel_initial_size
except ImportError:
    Window = None


class PanelContract(unittest.TestCase):
    def test_internal_panel_rejects_direct_launch(self):
        with patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['gnome-panel']), 2)

    def test_runner_validates_parent_and_uses_same_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.txt'
            path.write_bytes(b'GNOME genuine backend proof')
            body = json.dumps({'operation':'checksum','inputs':[path.as_uri()],
                               'options':{'algorithm':'sha256'}}).encode()
            env = dict(os.environ, PENTAD_TOOL_PARENT_PID='1')
            result = subprocess.run(runner_argv(), input=body, capture_output=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(json.loads(result.stdout)['cancelled'])
            env['PENTAD_TOOL_PARENT_PID'] = str(os.getpid())
            result = subprocess.run(runner_argv(), input=body, capture_output=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), json.loads(result.stdout)['text'])

@unittest.skipUnless(Window,'Requires Qt fixture')
class PanelGui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        cls.app = QApplication.instance() or QApplication(['pentad-panel-test'])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_initial_workarea_only_for_owned_panel(self):
        self.assertEqual(panel_initial_size('390x1408'), (390, 1408))
        self.assertEqual(panel_initial_size('322x360'), (322, 360))
        for invalid in ('391x1408', '390x32769', '320x359', '390x1408\n', None):
            self.assertEqual(panel_initial_size(invalid), (390, 760))
        with patch.dict(os.environ, {'PENTAD_GNOME_PANEL_SIZE': '390x1408'}):
            panel = Window(shell_panel=True); standalone = Window()
            self.addCleanup(panel.close); self.addCleanup(standalone.close)
            self.assertEqual((panel.width(), panel.height()), (390, 1408))
            self.assertEqual((standalone.width(), standalone.height()), (390, 760))

    def test_focus_signal_only_for_own_explicit_mouse_press(self):
        panel=Window(shell_panel=True); other=Window()
        self.addCleanup(panel.close); self.addCleanup(other.close)
        panel.show(); other.show(); self.app.processEvents()
        p=panel.catalog.search
        synthetic=QMouseEvent(QEvent.MouseButtonPress, QPointF(3,3), QPointF(3,3),
                              Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        with contextlib.redirect_stdout(io.StringIO()) as msg:
            self.app.sendEvent(p,synthetic)
            QTest.mouseMove(p)
            QTest.mouseClick(other.catalog.search,Qt.LeftButton)
        self.assertEqual(msg.getvalue(),'')
        with contextlib.redirect_stdout(io.StringIO()) as msg:
            QTest.mouseClick(p,Qt.LeftButton)
        self.assertEqual(msg.getvalue(),'FOCUS\n')
        panel.close(); panel.show() # closing removes the application filter
        QTest.qWait(100)
        with contextlib.redirect_stdout(io.StringIO()) as msg:
            QTest.mouseClick(p,Qt.LeftButton)
        self.assertEqual(msg.getvalue(),'')

    def test_full_height_converter_result_keeps_labels_and_actions_together(self):
        import shutil
        if not shutil.which('magick'):
            self.skipTest('ImageMagick is required for real conversion')
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'demo.png'
            image=QImage(80,48,QImage.Format_RGB32); image.fill(0xff183c53)
            self.assertTrue(image.save(str(source))); raw=source.read_bytes()
            panel=Window([source],shell_panel=True); self.addCleanup(panel.close)
            panel.resize(390,1408); panel.show(); panel.choose('image.convert','webp')
            loop=QEventLoop(); answers=[]
            panel.finished.connect(lambda answer:(answers.append(answer),loop.quit()))
            with contextlib.redirect_stdout(io.StringIO()): QTest.mouseClick(panel.run,Qt.LeftButton)
            timer=QTimer(); timer.setSingleShot(True); timer.timeout.connect(loop.quit); timer.start(10000)
            if not answers: loop.exec()
            timer.stop(); QTest.qWait(20)
            self.assertTrue(answers and answers[0]['ok'],answers)
            self.assertEqual(source.read_bytes(),raw); self.assertTrue(source.with_suffix('.webp').is_file())
            for height in (1408,760,500):
                panel.resize(390,height); QTest.qWait(30)
                self.assertLessEqual(panel.option_name.height(),42)
                self.assertLessEqual(panel.state.height(),42)
                visible=[panel.stage,panel.dial,panel.option_name,panel.track,panel.state,
                         panel.run,panel.result,panel.openDir]
                for a,b in zip(visible,visible[1:]):
                    gap=b.geometry().top()-a.geometry().bottom()-1
                    self.assertGreaterEqual(gap,0)
                    self.assertLessEqual(gap,16)
                self.assertTrue(panel.openDir.isEnabled())

    def test_panel_frameless_standalone_unchanged_and_real_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.txt'; raw=b'real input';path.write_bytes(raw)
            w=Window([path],shell_panel=True); standalone=Window()
            self.addCleanup(w.close);self.addCleanup(standalone.close)
            self.assertTrue(w.windowFlags() & Qt.FramelessWindowHint)
            self.assertFalse(standalone.windowFlags() & Qt.FramelessWindowHint)
            self.assertTrue(w.acceptDrops())
            w.show(); w.choose('checksum'); self.assertTrue(w.run.isEnabled())
            loop=QEventLoop(); answers=[]
            w.finished.connect(lambda answer:(answers.append(answer),loop.quit()))
            QTest.mouseClick(w.run,Qt.LeftButton)
            timer=QTimer();timer.setSingleShot(True);timer.timeout.connect(loop.quit);timer.start(10000)
            if not answers:loop.exec()
            timer.stop()
            self.assertTrue(answers and answers[0]['ok'],answers)
            self.assertIn(hashlib.sha256(raw).hexdigest(),answers[0]['text'])
            self.assertEqual(path.read_bytes(),raw)
            with contextlib.redirect_stdout(io.StringIO()) as msg:w.request_panel_hide()
            self.assertEqual(msg.getvalue(),'HIDE\n')
