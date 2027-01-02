import json
from pathlib import Path
import sys
import tempfile
import unittest
from pentad_tools.theme import parse_qt_snapshot,resolve


def fixture(accent='#8350B0'):
    return {'schema':1,'platform':'wayland','scheme':'dark','high_contrast':False,
            'palette':{'surface':'#202326','text':'#FCFCFC','view':'#141618','viewText':'#FCFCFC',
                       'button':'#292C30','buttonText':'#FCFCFC','accent':accent,'highlightedText':'#FFFFFF'}}


def wire(snapshot): return json.dumps(snapshot).encode('ascii')


class FreshNativeQtProtocol(unittest.TestCase):
    def test_strict_native_platform_and_roles(self):
        data=fixture();self.assertEqual(parse_qt_snapshot(wire(data),'wayland'),data)
        self.assertIsNone(parse_qt_snapshot(wire(data),'xcb'))
        self.assertIsNone(parse_qt_snapshot(wire(data),'offscreen'))
        for bad in (b'',b'{}',b'\xff',b' '*2049):self.assertIsNone(parse_qt_snapshot(bad,'wayland'))
        d=fixture();d['palette']['accent']='bad';self.assertIsNone(parse_qt_snapshot(wire(d),'wayland'))
        d=fixture();d['palette'].pop('surface');self.assertIsNone(parse_qt_snapshot(wire(d),'wayland'))
        d=fixture();d['palette']['unknown']='#ABABAB';self.assertIsNone(parse_qt_snapshot(wire(d),'wayland'))
        for value in (True,1.0,2):
            d=fixture();d['schema']=value;self.assertIsNone(parse_qt_snapshot(wire(d),'wayland'))


try:
    from PySide6.QtGui import QColor,QPalette
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.gui import Window
    from pentad_tools.system_appearance import NativeQtAppearance
except ImportError:
    Window=None


@unittest.skipUnless(Window,'Requires Qt')
class RealWindowFreshQt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['refresh-test'])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_fresh_sampler_overrides_stale_live_qt_and_portal(self):
        w=Window(shell_panel=True);self.addCleanup(w.close);w.show();a=w.appearance
        self.assertFalse(a.qt_native.enabled) # actual offscreen cannot masquerade as native KDE
        a.native_qt=True
        a.portal.values.update({'color-scheme':'dark','accent-color':'#3DAEE9'})
        prior=self.app.palette();self.addCleanup(lambda:self.app.setPalette(prior))
        p=QPalette(prior);source=fixture('#3DAEE9')['palette']
        for name,role in [('surface',QPalette.Window),('text',QPalette.WindowText),('view',QPalette.Base),
                          ('viewText',QPalette.Text),('button',QPalette.Button),('buttonText',QPalette.ButtonText),
                          ('accent',QPalette.Accent),('highlightedText',QPalette.HighlightedText)]:
            p.setColor(role,QColor(source[name]))
        self.app.setPalette(p);QTest.qWait(20)
        before=dict(w.colors); fresh=fixture();a.qt_native.snapshot=fresh;a.qt_native.changed.emit();QTest.qWait(20)
        expected=resolve(qt_scheme='dark',qt_palette=fresh['palette'],portal=a.portal.values,native_qt=True)
        self.assertEqual(w.colors,expected.roles);self.assertNotEqual(w.colors['accent'],before['accent'])
        self.assertEqual(self.app.palette().color(QPalette.Accent).name(),'#3daee9')
        self.assertEqual(a.portal.values['accent-color'],'#3DAEE9')
        w.use_theme('light');manual=dict(w.colors)
        a.qt_native.snapshot=fixture('#A2514B');a.qt_native.changed.emit();QTest.qWait(20)
        self.assertEqual(w.colors,manual)
        a.qt_native.snapshot=None;a.qt_native.changed.emit();QTest.qWait(20)
        self.assertEqual(w.colors,manual);w.use_theme('system')
        self.assertNotEqual(w.colors['accent'],expected.roles['accent'])
        w.close();self.assertTrue(a.qt_native._closed)

    def test_debounced_event_sampler_failure_timeout_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            script=Path(root)/'sample.py'
            script.write_text('print('+repr(wire(fixture()).decode())+')\n')
            class Sampler(NativeQtAppearance):
                def __init__(self):
                    super().__init__();self.enabled=True;self.runs=0
                def _invocation(self): return Path(sys.executable),script
                def _parse(self,raw): return parse_qt_snapshot(raw,'wayland')
                def _read(self):
                    self.runs+=1;super()._read()
            sampler=Sampler();self.addCleanup(sampler.close)
            sampler.schedule();sampler.schedule();sampler.schedule();QTest.qWait(100)
            self.assertEqual(sampler.runs,0)
            QTest.qWait(500);self.assertEqual(sampler.runs,1);self.assertEqual(sampler.snapshot,fixture())
            QTest.qWait(400);self.assertEqual(sampler.runs,1) # no polling
            script.write_text('print("{}")\n');sampler.schedule();QTest.qWait(600)
            self.assertIsNone(sampler.snapshot);self.assertEqual(sampler.runs,2)
            script.write_text('print('+repr(wire(fixture()).decode())+')\n');sampler.schedule();QTest.qWait(600)
            self.assertEqual(sampler.snapshot,fixture())
            script.unlink();sampler.schedule();QTest.qWait(500);self.assertIsNone(sampler.snapshot)
            script.write_text('print('+repr(wire(fixture()).decode())+')\n');sampler.schedule();QTest.qWait(600)
            self.assertEqual(sampler.snapshot,fixture())
            script.write_text('import time;time.sleep(5)\n');sampler.schedule();QTest.qWait(2450)
            self.assertIsNone(sampler.snapshot);self.assertIsNone(sampler._proc)
            sampler.schedule();QTest.qWait(450);self.assertIsNotNone(sampler._proc)
            sampler.close();QTest.qWait(100);self.assertIsNone(sampler._proc)
            before=sampler.runs;sampler.schedule();QTest.qWait(400);self.assertEqual(before,sampler.runs)
