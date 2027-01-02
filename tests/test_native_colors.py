import json
import unittest
from pentad_tools.theme import parse_gtk_snapshot,resolve,backgrounds,contrast


def fixture(scheme):
    if scheme=='dark':
        colors={'window_bg_color':'#FF242428','window_fg_color':'#FFF5F5F5',
                'view_bg_color':'#FF1D1D20','view_fg_color':'#FFF5F5F5',
                'sidebar_bg_color':'#FF2E2E32','card_bg_color':'#0DFFFFFF',
                'system_accent':'#FFED5B00'}
    else:
        colors={'window_bg_color':'#FFFAFAFA','window_fg_color':'#FF171718',
                'view_bg_color':'#FFFFFFFF','view_fg_color':'#FF171718',
                'sidebar_bg_color':'#FFEBEBED','card_bg_color':'#FFF7F7F9',
                'system_accent':'#FF9141AC'}
    return dict(schema=1,scheme=scheme,high_contrast=False,colors=colors)


def encode(x): return json.dumps(x).encode('ascii')


class NativeColors(unittest.TestCase):
    def test_strict_payload(self):
        for scheme in ('light','dark'):
            self.assertEqual(parse_gtk_snapshot(encode(fixture(scheme))),fixture(scheme))
        for data in (b'garbage',b' '*2049, b'\xff',b'[]',b'{}',b'null'):
            self.assertIsNone(parse_gtk_snapshot(data))
        for value in (True,999,1.0,'1'):
            d=fixture('dark');d['schema']=value;self.assertIsNone(parse_gtk_snapshot(encode(d)))
        for color in ('red',1,'#ABC',None,'#GGFFFFFF'):
            d=fixture('dark');d['colors']['view_bg_color']=color;self.assertIsNone(parse_gtk_snapshot(encode(d)))
        d=fixture('dark');d['colors']['unknown']='\x23FF0000';self.assertIsNone(parse_gtk_snapshot(encode(d)))
        d=fixture('light');d['colors'].pop('window_fg_color');self.assertIsNone(parse_gtk_snapshot(encode(d)))

    def test_roles_match_native_fixture_not_qt(self):
        qt={'surface':'#192D18','text':'#FFFFFF','accent':'#00FF00'}
        for scheme,expected in (('dark',('#1D1D20','#2E2E32','#39393C')),('light',('#FFFFFF','#EBEBED','#F7F7F9'))):
            snapshot=parse_gtk_snapshot(encode(fixture(scheme)))
            result=resolve(qt_palette=qt,portal={'color-scheme':scheme},gtk_snapshot=snapshot)
            self.assertIn('GNOME libadwaita',result.source)
            self.assertEqual(tuple(result.roles[k] for k in ('surface','surfaceRaised','surfaceOverlay')),expected)
            self.assertIn('libadwaita accent',result.source)
            for k in ('text','textMuted','textStrong','success','error','warning'):
                self.assertGreaterEqual(min(contrast(result.roles[k], bg) for bg in backgrounds(result.roles)),4.5)
            self.assertGreaterEqual(min(contrast(result.roles['accent'],bg) for bg in backgrounds(result.roles)),3)

    def test_native_accent_precedence_manual_and_contrast(self):
        g=fixture('dark'); p={'color-scheme':'dark','accent-color':'#75A5FF'}
        auto=resolve(portal=p,gtk_snapshot=g)
        self.assertIn('libadwaita accent',auto.source)
        self.assertEqual(auto.roles['accent'],resolve(gtk_snapshot=g).roles['accent'])
        del g['colors']['system_accent'];self.assertIn('portal accent',resolve(portal=p,gtk_snapshot=g).source)
        self.assertEqual(resolve('light',gtk_snapshot=g).roles,resolve('light').roles)
        g['high_contrast']=True
        high=resolve(gtk_snapshot=g);self.assertTrue(high.high_contrast)
        self.assertEqual(high.roles['surface'],'#000000')
        for k in ('text','textMuted','textStrong','success','error','warning'):
            self.assertGreaterEqual(min(contrast(high.roles[k], bg) for bg in backgrounds(high.roles)),7)

    def test_actual_kde_palette_roles_and_stale_portal(self):
        qt={'surface':'#202326','text':'#FCFCFC','view':'#141618','viewText':'#FCFCFC',
            'button':'#292C30','buttonText':'#FCFCFC','accent':'#8350B0','highlightedText':'#FFFFFF'}
        portal={'color-scheme':'light','accent-color':'#3DAEE9'}
        t=resolve(qt_scheme='dark',qt_palette=qt,portal=portal,native_qt=True)
        self.assertEqual(t.scheme,'dark');self.assertIn('native Qt semantic palette',t.source)
        self.assertEqual([t.roles[x] for x in ('surface','surfaceRaised','surfaceOverlay')],
                         [qt[x] for x in ('view','surface','button')])
        self.assertIn('native Qt accent',t.source); self.assertNotIn('portal accent',t.source)
        before=t.roles['accent'];qt['accent']='#3DAEE9'
        self.assertNotEqual(resolve(qt_scheme='dark',qt_palette=qt,portal=portal,native_qt=True).roles['accent'],before)
        generic=resolve(qt_scheme='dark',qt_palette=qt,portal=portal)
        self.assertEqual(generic.scheme,'light');self.assertIn('portal accent',generic.source)
        del qt['view'];self.assertIn('Qt palette',resolve(qt_scheme='dark',qt_palette=qt,portal=portal,native_qt=True).source)
        for k in ('text','textMuted','textStrong','success','error','warning'):
            self.assertGreaterEqual(min(contrast(t.roles[k], bg) for bg in backgrounds(t.roles)),4.5)

    def test_incoherent_stale_or_missing_native_falls_back(self):
        p={'color-scheme':'dark'}; qt={'surface':'#131E15','text':'#FFFFFF'}
        for snap in (None,fixture('light')):
            self.assertIn('Qt palette',resolve(qt_palette=qt,portal=p,gtk_snapshot=snap).source)
        snap=fixture('dark');snap['colors']['view_bg_color']='#FFFFFFFF'
        self.assertIn('Qt palette',resolve(qt_palette=qt,portal=p,gtk_snapshot=snap).source)
        snap=fixture('dark');snap['colors']['window_bg_color']='#55111111'
        self.assertIn('Qt palette',resolve(qt_palette=qt,portal=p,gtk_snapshot=snap).source)


try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from pentad_tools.gui import Window
except ImportError:
    Window=None


@unittest.skipUnless(Window,'Requires Qt')
class NativeWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['native-colors-test'])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_actual_entrypoint_updates_without_layout_change(self):
        w=Window(shell_panel=True);self.addCleanup(w.close);w.show();QTest.qWait(20)
        a=w.appearance; before=w.size()
        for scheme in ('dark','light'):
            a.portal.values['color-scheme']=scheme
            a.gtk.snapshot=fixture(scheme);a.gtk.changed.emit();QTest.qWait(20)
            self.assertIn('GNOME libadwaita',a.current.source)
            self.assertEqual(w.size(),before)
        w.use_theme('dark'); prior=dict(w.colors)
        a.gtk.snapshot=fixture('light');a.gtk.changed.emit();QTest.qWait(20)
        self.assertEqual(w.colors,prior)
        w.use_theme('system');self.assertIn('GNOME libadwaita',a.current.source)
        w.close();self.assertTrue(a.gtk._closed)
