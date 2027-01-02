"""Controlled metrics and actual Qt layout tests; not native-DE visual proof."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from pentad_tools.density import DEFAULT,clean_metrics,resolve_density
from pentad_tools.theme import parse_gtk_snapshot,parse_qt_snapshot,resolve,parse_color,backgrounds,contrast
from test_native_colors import fixture as gtk_fixture
from test_native_qt_refresh import fixture as qt_fixture


LOW={'margin':0,'gap_x':1,'gap_y':2,'padding_x':2,'padding_y':2,'button_height':20,'entry_height':24,'row_height':16}
HIGH={'margin':128,'gap_x':128,'gap_y':128,'padding_x':128,'padding_y':128,'button_height':128,'entry_height':128,'row_height':128}


class DensityTokens(unittest.TestCase):
    def test_strict_clamp_and_default(self):
        for bad in (None,{}, {'gap_x':True},{'gap_x':-1},{'gap_x':257},{'gap_x':3.5},{'radius':10},'native'):
            self.assertIsNone(clean_metrics(bad));self.assertEqual(resolve_density(bad),DEFAULT)
        a,b=resolve_density(LOW),resolve_density(HIGH)
        self.assertEqual((a.gap_x,a.gap_y,a.button,a.search),(4,4,34,40))
        self.assertEqual((b.outer,b.editor,b.row,b.button,b.search),(12,20,64,42,48))
        for d in (a,b,DEFAULT):
            self.assertGreaterEqual(d.tile,44);self.assertGreaterEqual(d.row,50);self.assertGreaterEqual(d.chip,28)

    def test_snapshot_schema2_metrics_independently_validated(self):
        g=gtk_fixture('dark');g.update(schema=2,metrics=HIGH)
        q=qt_fixture();q.update(schema=2,metrics=LOW)
        self.assertEqual(parse_gtk_snapshot(json.dumps(g).encode())['metrics'],HIGH)
        self.assertEqual(parse_qt_snapshot(json.dumps(q).encode(),'wayland')['metrics'],LOW)
        g['metrics']={'margin':-20};q['metrics']={'gap_y':False}
        self.assertIsNone(parse_gtk_snapshot(json.dumps(g).encode())['metrics'])
        self.assertIsNone(parse_qt_snapshot(json.dumps(q).encode(),'wayland')['metrics'])
        self.assertIsNone(parse_qt_snapshot(json.dumps(q).encode(),'offscreen'))

    def test_native_alpha_only_internal_opaque_surfaces(self):
        g=gtk_fixture('dark');g['colors']['card_bg_color']='#14FFFFFF'
        t=resolve(gtk_snapshot=g);self.assertEqual(t.roles['layerWash'],'#14FFFFFF')
        q=qt_fixture()['palette'];q.update(view='#80000000',button='#22FFFFFF',viewText='#CCFFFFFF')
        t=resolve(qt_scheme='dark',qt_palette=q,native_qt=True)
        self.assertIn('native Qt semantic palette',t.source)
        for k in ('surface','surfaceRaised','surfaceOverlay'):self.assertEqual(parse_color(t.roles[k])[3],255)
        for k in ('text','textMuted','textStrong','success','error','warning'):
            self.assertGreaterEqual(min(contrast(t.roles[k],x) for x in backgrounds(t.roles)),4.5)
        q['surface']='#80202326';t=resolve(qt_scheme='dark',qt_palette=q,native_qt=True)
        self.assertNotIn('native Qt semantic palette',t.source)
        h=resolve('contrast',gtk_snapshot=g)
        for k in ('layerWash','layerHover','layerPressed','layerWell','layerSelected'):self.assertEqual(parse_color(h.roles[k])[3],255)


try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from pentad_tools.gui import Window
    from pentad_tools.appearance import Button
    from pentad_tools.qt_density import read_metrics
except ImportError:
    Window=None


@unittest.skipUnless(Window,'Requires Qt')
class RealDensityLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['density-test'])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_actual_qstyle_supported_metrics_and_font_dpi(self):
        before=read_metrics(self.app.style(),self.app.font());self.assertIsNotNone(before)
        bigger=self.app.font();bigger.setPointSize(max(10,bigger.pointSize()+7))
        after=read_metrics(self.app.style(),bigger);self.assertIsNotNone(after)
        self.assertGreaterEqual(after['button_height'],before['button_height'])
        self.assertGreaterEqual(after['entry_height'],before['entry_height'])

    def test_real_drawer_geometry_and_no_duplicate_layout(self):
        w=Window(shell_panel=True);self.addCleanup(w.close);w.show();QTest.qWait(20)
        a=w.appearance; a.portal.values['color-scheme']='dark'; source=gtk_fixture('dark')
        for width,height in ((390,1408),(390,760),(320,360)):
            w.resize(width,height);QTest.qWait(20)
            for metrics in (LOW,HIGH):
                source.update(schema=2,metrics=metrics);a.gtk.snapshot=source;a.gtk.changed.emit();QTest.qWait(20)
                self.assertEqual(w.width(),width);self.assertEqual(w.height(),height)
                self.assertEqual(w.catalog.search.height(),w.density.search)
                self.assertEqual(w.catalog.landing.height(),w.density.landing)
                self.assertTrue(all(x.width()>=36 for x in w.catalog.filters.values()))
                self.assertTrue(w.catalog.search.geometry().right()<=w.catalog.width())
                self.assertTrue(w.catalog.theme.geometry().right()<=w.catalog.width())
                layout_updates=w._density_updates; a.gtk.changed.emit();a.geometry_changed();QTest.qWait(30)
                self.assertEqual(w._density_updates,layout_updates)
        w.catalog.search.setFocus();QTest.keyClicks(w.catalog.search,'webp');QTest.keyClick(w.catalog.search,Qt.Key_Down)
        self.assertTrue(any(row.highlighted for row in w.catalog.rows.values()))
        QTest.keyClick(w.catalog.search,Qt.Key_Return);QTest.qWait(20)
        self.assertEqual(w.operation,'image.convert')
        self.assertEqual(w.value,'webp');self.assertEqual(w.width(),320)
        self.assertEqual(w.track.height(),w.density.chip+6)
        self.assertTrue(all(b.height()==w.density.chip for b in w.options))
        self.assertGreaterEqual(w.run.height(),34)
        collection=w._density_updates;a.gtk.snapshot=None;a.gtk.changed.emit();QTest.qWait(20)
        self.assertEqual(w.density,DEFAULT);self.assertEqual(w._density_updates,collection+1)

    def test_actual_kde_rail_remains_narrow_on_density_change(self):
        from pentad_tools.kde_edge import EdgeSidebar,RAIL_WIDTH
        w=EdgeSidebar();self.addCleanup(w.close);w.show();QTest.qWait(20)
        for metrics in (HIGH,LOW):
            w.apply_density(resolve_density(metrics));QTest.qWait(20)
            self.assertEqual(w.width(),RAIL_WIDTH);self.assertEqual(w.maximumWidth(),RAIL_WIDTH)
            self.assertEqual(w._edge_state,'rail')
            self.assertFalse(w.testAttribute(Qt.WA_TranslucentBackground))

    def test_manual_appearance_preserved_and_local_latency(self):
        w=Window(shell_panel=True);self.addCleanup(w.close);w.show();QTest.qWait(20)
        w.use_theme('dark');before=dict(w.colors);samples=[]
        for i in range(12):
            start=time.perf_counter();w.apply_density(resolve_density(HIGH if i%2 else LOW));self.app.processEvents()
            samples.append((time.perf_counter()-start)*1000)
        self.assertEqual(w.colors,before)
        print('CONTROLLED_OFFSCREEN_DENSITY_APPLY_MS median=%.3f max=%.3f n=%d' % (sorted(samples)[len(samples)//2],max(samples),len(samples)))
