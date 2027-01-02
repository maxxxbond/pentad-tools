"""Theme roles and the real GUI entrypoint's event-driven mode semantics."""
import unittest
from pentad_tools.theme import (MODES,backgrounds,contrast,luminance,portal_value,resolve)


class Tokens(unittest.TestCase):
    def test_strict_portal_values(self):
        self.assertEqual(portal_value('color-scheme',1),'dark')
        self.assertEqual(portal_value('color-scheme',2),'light')
        for value in (0,3,-1,True,'dark',None): self.assertIsNone(portal_value('color-scheme',value))
        self.assertIs(portal_value('contrast',1),True)
        self.assertIs(portal_value('contrast',0),False)
        for value in (True,2,'1',None): self.assertIsNone(portal_value('contrast',value))
        self.assertEqual(portal_value('accent-color',(0.,.5,1.)),'#0080FF')
        for value in ((-1,0,1),(0,0,float('nan')),(0,0,float('inf')),(0,1,1.1),(0,0),True,['0',0,1],(True,0,1)):
            self.assertIsNone(portal_value('accent-color',value))

    def test_real_palette_and_portal_priorities(self):
        palette={'surface':'#E3EDF8','text':'#101622','accent':'#4B52E2'}
        t=resolve(qt_scheme='light',qt_palette=palette)
        self.assertEqual(t.roles['surface'],palette['surface'])
        self.assertIn('Qt palette',t.source)
        self.assertEqual(t.scheme,'light')
        d=resolve(qt_scheme='light',qt_palette=palette,portal={'color-scheme':'dark','accent-color':'#FFA500'})
        self.assertEqual(d.scheme,'dark')
        self.assertLess(luminance(d.roles['surface']),.18)
        self.assertIn('portal accent',d.source)
        self.assertNotEqual(d.roles['accent'],resolve(qt_scheme='dark').roles['accent'])
        self.assertEqual(resolve('light',qt_scheme='dark',portal={'contrast':True}).scheme,'light')
        self.assertFalse(resolve('light',qt_scheme='dark',portal={'contrast':True}).high_contrast)
        self.assertTrue(resolve(portal={'contrast':True}).high_contrast)
        self.assertTrue(resolve(qt_high=True).high_contrast)
        self.assertTrue(resolve('contrast',qt_scheme='dark').high_contrast)
        self.assertEqual(resolve(qt_palette={'surface':'#303030','text':'#EEEEEE'}).scheme,'dark')

    def test_semantic_contrast_matrix(self):
        palettes=({}, {'surface':'#111827','text':'#F3F4F6','accent':'#77AAFF'},
                  {'surface':'#E3EDF8','text':'#101622','accent':'#FFFF00'},
                  {'surface':'#707070','text':'#FFFFFF','accent':'#999999'},
                  {'surface':'#999999','text':'#000000','accent':'#FF0000'},
                  {'surface':'#FFFFFFFF','text':'#FF101010','accent':'#FF4BC028'},
                  {'surface':'bad','text':'also invalid','accent':'invalid'})
        for mode in MODES:
            for scheme in ('dark','light'):
                for palette in palettes:
                    with self.subTest(mode=mode,scheme=scheme,palette=palette):
                        t=resolve(mode,qt_scheme=scheme,qt_palette=palette,
                                  portal={'accent-color':'#FFA500'} if mode=='system' else {})
                        threshold=7 if t.high_contrast else 4.5
                        surfaces=backgrounds(t.roles)
                        for role in ('text','textMuted','textStrong','success','error','warning'):
                            self.assertGreaterEqual(min(contrast(t.roles[role],b) for b in surfaces),threshold)
                        for role in ('accent','accentTextHover','accentTextPressed'):
                            self.assertGreaterEqual(contrast(t.roles['onAccentText'],t.roles[role]),threshold)
                        self.assertGreaterEqual(min(contrast(t.roles['accent'],b) for b in surfaces),3)


try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor,QPalette
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QMenu
    from pentad_tools.gui import Window
    from pentad_tools.system_appearance import PortalAppearance,NAMESPACE,parse_gvariant_rgb
except ImportError:
    Window=None


@unittest.skipUnless(Window,'Requires Qt')
class RealWindowAppearance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['theme-test'])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.w=Window(); self.addCleanup(self.w.close)
        self.w.show(); QTest.qWait(20)

    def test_strict_gvariant_fallback_parser(self):
        self.assertEqual(parse_gvariant_rgb(b'(<<(0.2, 0.4, 0.8)>>,)\n'),'#3366CC')
        self.assertEqual(parse_gvariant_rgb(b'(<(double 0.9, double 0.1, double 0.2)>,)'),'#E61A33')
        for bad in (b'(<<(1, 0, 0)>,)',b'(<<(1,0,9)>>,)',b'(<<(1,NaN,0)>>,)',
                    b'(<<(1,0,0)>>,) surprise',b'(<<(1,0,0,1)>>,)',b'X'*513,b'\xff'):
            self.assertIsNone(parse_gvariant_rgb(bad))

    def test_actual_window_system_events_override_and_restoration(self):
        a=self.w.appearance
        self.assertEqual(a.mode,'system')
        a.portal.settingChanged(NAMESPACE,'color-scheme',1);QTest.qWait(20)
        self.assertEqual(a.current.scheme,'dark'); self.assertTrue(self.w.dark)
        self.w.use_theme('light')
        self.assertFalse(self.w.dark)
        a.portal.settingChanged(NAMESPACE,'contrast',1);QTest.qWait(20)
        self.assertEqual(a.mode,'light');self.assertFalse(a.current.high_contrast)
        self.w.use_theme('system');self.assertTrue(self.w.dark);self.assertTrue(a.current.high_contrast)
        self.assertIn('high contrast',self.w.catalog.theme.accessibleName())
        a.portal.settingChanged(NAMESPACE,'color-scheme',2);QTest.qWait(20)
        self.assertFalse(self.w.dark);self.assertTrue(a.current.high_contrast)

    def test_stock_qt_palette_is_not_taken_for_a_desktop_theme(self):
        from PySide6.QtWidgets import QStyleFactory
        from pentad_tools.theme import ROLES
        a=self.w.appearance; old=self.app.palette();self.addCleanup(lambda:self.app.setPalette(old))
        self.app.setPalette(QStyleFactory.create('Fusion').standardPalette()); a.portal.values.clear(); a.refresh()
        self.assertEqual(a.current.roles['accent'],ROLES[a.current.scheme]['accent'])
        self.assertEqual(a.current.roles['surface'],ROLES[a.current.scheme]['surface'])

    def test_real_qt_palette_change_and_manual_override(self):
        a=self.w.appearance; old=self.app.palette();self.addCleanup(lambda:self.app.setPalette(old))
        # Do not assume the offscreen platform's scheme; keep its actual palette coherent.
        is_dark=a.current.scheme=='dark'; p=QPalette(old)
        surface='#15212D' if is_dark else '#E5EDF2'; ink='#FCFCFC' if is_dark else '#111820'
        p.setColor(QPalette.Window,QColor(surface));p.setColor(QPalette.WindowText,QColor(ink))
        p.setColor(getattr(QPalette,'Accent',QPalette.Highlight),QColor('#4488DD'))
        self.app.setPalette(p);QTest.qWait(30)
        self.assertEqual(self.w.colors['surface'].lower(),surface.lower())
        self.w.use_theme('dark'); prior=dict(self.w.colors)
        self.app.setPalette(old);QTest.qWait(30)
        self.assertEqual(self.w.colors,prior)

    def test_actual_theme_button_menu_all_modes(self):
        QTest.mouseClick(self.w.catalog.theme,Qt.LeftButton);QTest.qWait(20)
        menu=self.w.findChild(QMenu)
        self.assertIsNotNone(menu)
        self.assertEqual([x.text() for x in menu.actions()],["Appearance","System","Light","Dark","High contrast","","Open Tools as","Side panel","Window"])
        self.assertTrue(menu.actions()[1].isChecked())
        menu.actions()[4].trigger()
        self.assertEqual(self.w.appearance.mode,'contrast'); self.assertTrue(self.w.appearance.current.high_contrast)
        menu.hide()

    def test_unknown_portal_event_and_owner_loss_fail_to_fallback(self):
        a=self.w.appearance; p=a.portal
        p.settingChanged('unrelated.namespace','color-scheme',1)
        self.assertNotIn('color-scheme',p.values)
        p.settingChanged(NAMESPACE,'color-scheme',1);p.settingChanged(NAMESPACE,'accent-color',(1.,0.,0.))
        self.assertEqual(p.values['color-scheme'],'dark')
        p.ownerChanged('org.freedesktop.portal.Desktop','owner','')
        self.assertFalse(p.values)
        self.w.close(); before=a.current
        p.settingChanged(NAMESPACE,'color-scheme',2);QTest.qWait(20)
        self.assertEqual(a.current,before)


