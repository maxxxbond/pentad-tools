import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from pentad_tools.kde_panel import acquire_edge_lock


class EdgeCapability(unittest.TestCase):
    def test_only_one_rail_and_unsafe_runtime_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            fd = acquire_edge_lock(root)
            try:
                with self.assertRaises(OSError):
                    acquire_edge_lock(root)
            finally:
                os.close(fd)
            fd = acquire_edge_lock(root)
            os.close(fd)
            os.chmod(root, 0o755)
            with self.assertRaises(OSError):
                acquire_edge_lock(root)

    def test_real_qt_loop_exits_and_releases_runtime_flock(self):
        if EdgeSidebar is None:
            self.skipTest("Requires GUI dependencies")
        with tempfile.TemporaryDirectory() as root:
            child_code = """
import os,sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from pentad_tools.kde_panel import acquire_edge_lock
from pentad_tools.kde_edge import EdgeSidebar
from pentad_tools.kde_edge_lock import KdeLockGuard
fd=acquire_edge_lock(sys.argv[1])
try:
    app=QApplication(['edge-loop-regression']); app.setQuitOnLastWindowClosed(False)
    w=EdgeSidebar(); w.bind_exit(lambda:app.exit(0)); w.show()
    guard=KdeLockGuard(w.fail_closed,w)
    QTimer.singleShot(20,guard.aboutToLock)
    QTimer.singleShot(1500,lambda:app.exit(88))
    rc=app.exec()
    assert w.isHidden() and w._shutdown_started and not w.acceptDrops()
finally:
    os.close(fd)
raise SystemExit(rc)
"""
            child = subprocess.run([sys.executable, "-c", child_code, root],
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, timeout=5, text=True)
            self.assertEqual(child.returncode, 0, child.stderr)
            fd = acquire_edge_lock(root)
            os.close(fd)

    def test_edge_cannot_preselect_files_or_focus_on_map(self):
        env = {**os.environ, "XDG_CURRENT_DESKTOP": "GNOME", "QT_QPA_PLATFORM": "offscreen"}
        for args in (["--edge", "--focus"], ["--edge", "/tmp/some-file"]):
            child = subprocess.run([sys.executable, "-m", "pentad_tools", "kde-panel", *args], env=env,
                                   capture_output=True, timeout=5, text=True)
            self.assertEqual(child.returncode, 2)
            self.assertNotIn("show()", child.stderr)


try:
    from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from pentad_tools.kde_edge import EdgeSidebar, PANEL_WIDTH, RAIL_WIDTH, DRAG_LEAVE_GRACE_MS
except ImportError:
    EdgeSidebar = None


@unittest.skipUnless(EdgeSidebar, "Requires GUI dependencies")
class EdgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        cls.app = QApplication.instance() or QApplication(["edge-tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = pathlib.Path(self.tmp.name, "report.txt")
        self.file.write_text("actual fixture")
        self.window = EdgeSidebar()
        self.requests = []
        self.keyboard = []
        self.window.bind_edge_resize(lambda width: self.requests.append(width) or True)
        self.window.bind_keyboard(lambda enabled: self.keyboard.append(enabled) or True)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def mime(self, remote=False):
        class Mime(QMimeData):
            reads = 0
            def urls(self):
                self.reads += 1
                return super().urls()
        mime = Mime()
        mime.setUrls([QUrl.fromLocalFile(str(self.file))] + ([QUrl("https://example.test/a")] if remote else []))
        return mime

    def enter(self, mime, actions=Qt.CopyAction | Qt.MoveAction):
        event = QDragEnterEvent(QPoint(8, 100), actions, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dragEnterEvent(event)
        return event

    def confirm_width(self, width):
        # Offscreen simulation of compositor's configure. Production path never
        # calls resize() during a transition; the native guest must prove it.
        self.window.resize(width, 760)
        self.app.processEvents()

    def test_rail_is_narrow_and_passive_until_explicit_drag(self):
        handle = self.window.windowHandle()
        self.assertIsNotNone(handle)
        self.assertEqual(self.window.width(), RAIL_WIDTH)
        self.assertEqual(self.window._edge_state, "rail")
        self.assertFalse(self.window._full_page.isVisible())
        mime = self.mime()
        self.assertTrue(self.enter(mime).isAccepted())
        self.assertEqual(self.requests, [PANEL_WIDTH])
        self.assertEqual(self.window._edge_state, "expanding")
        self.assertEqual(self.window.width(), RAIL_WIDTH)
        self.assertEqual(mime.reads, 0)
        self.assertEqual(self.keyboard, [])
        move = QDragMoveEvent(QPoint(8, 105), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dragMoveEvent(move)
        self.assertTrue(move.isAccepted())
        self.assertEqual(mime.reads, 0)
        self.confirm_width(PANEL_WIDTH)
        self.assertIs(self.window.windowHandle(), handle)
        self.assertEqual(self.window._edge_state, "open")
        self.assertTrue(self.window._full_page.isVisible())
        self.assertEqual(self.keyboard, [])
        row = self.window.catalog.rows["Checksum"]
        self.window.catalog.area.ensureWidgetVisible(row)
        self.app.processEvents()
        point = row.mapTo(self.window, row.rect().center())
        drop = QDropEvent(QPointF(point), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertTrue(drop.isAccepted())
        self.assertEqual(drop.dropAction(), Qt.CopyAction)
        self.assertEqual(mime.reads, 1)
        self.assertEqual(self.window.paths(), [self.file])
        self.assertEqual(self.window.operation, "checksum")
        self.assertIsNone(self.window.job)
        self.assertFalse(self.window._opened_for_drag)
        self.assertEqual(self.file.read_text(), "actual fixture")

    def test_early_drop_rejects_without_reading(self):
        mime = self.mime()
        self.assertTrue(self.enter(mime).isAccepted())
        drop = QDropEvent(QPointF(8, 100), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertFalse(drop.isAccepted())
        self.assertEqual(mime.reads, 0)
        self.assertEqual(self.window.inputs.count(), 0)
        self.assertEqual(self.requests, [PANEL_WIDTH])
        self.assertEqual(self.window._edge_state, "failed")
        self.assertTrue(self.window.isHidden())

    def test_remote_and_move_only_rejected(self):
        mime = self.mime()
        self.assertFalse(self.enter(mime, Qt.MoveAction).isAccepted())
        self.assertEqual(self.requests, [])
        self.assertEqual(mime.reads, 0)
        mixed = self.mime(remote=True)
        self.assertTrue(self.enter(mixed).isAccepted())  # metadata cannot disclose URI validity
        self.confirm_width(PANEL_WIDTH)
        drop = QDropEvent(QPointF(8, 100), Qt.CopyAction, mixed, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertFalse(drop.isAccepted())
        self.assertEqual(mixed.reads, 1)
        self.assertEqual(self.window.inputs.count(), 0)
        self.assertEqual(self.requests, [PANEL_WIDTH, RAIL_WIDTH])
        self.confirm_width(RAIL_WIDTH)
        self.assertEqual(self.window._edge_state, "rail")
        self.assertFalse(self.window._full_page.isVisible())

    def test_leave_collapse_and_reentry_grace(self):
        mime = self.mime()
        self.assertTrue(self.enter(mime).isAccepted())
        self.confirm_width(PANEL_WIDTH)
        self.window.dragLeaveEvent(QDragLeaveEvent())
        self.assertTrue(self.window._leave_deadline.isActive())
        self.assertTrue(self.enter(mime).isAccepted())
        self.assertFalse(self.window._leave_deadline.isActive())
        self.window.dragLeaveEvent(QDragLeaveEvent())
        QTest.qWait(DRAG_LEAVE_GRACE_MS + 50)
        self.assertEqual(self.requests, [PANEL_WIDTH, RAIL_WIDTH])
        self.confirm_width(RAIL_WIDTH)
        self.assertEqual(self.window._edge_state, "rail")
        self.assertEqual(mime.reads, 0)

    def test_rail_click_and_hide_never_grab_keyboard(self):
        QTest.mouseClick(self.window._rail, Qt.LeftButton)
        self.assertEqual(self.requests, [PANEL_WIDTH])
        self.assertEqual(self.keyboard, [])
        self.confirm_width(PANEL_WIDTH)
        QTest.mouseClick(self.window.catalog.search, Qt.LeftButton)
        self.assertEqual(self.keyboard, [True])
        self.window.request_close()
        self.assertEqual(self.keyboard, [True, False])
        self.assertEqual(self.requests, [PANEL_WIDTH, RAIL_WIDTH])
        self.confirm_width(RAIL_WIDTH)
        self.assertEqual(self.window._edge_state, "rail")
        self.assertTrue(self.window.isVisible())
        self.window.close()  # Disable (or native dismissal), not just hiding
        self.assertTrue(self.window.isHidden())

    def test_close_releases_input_and_queues_exit_once(self):
        exits = []
        self.window.bind_exit(lambda: exits.append("exit"))
        mime = self.mime()
        self.assertTrue(self.enter(mime).isAccepted())
        self.window.fail_closed("Screen lock")
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.window.acceptDrops())
        self.assertFalse(self.window._transition_deadline.isActive())
        self.assertFalse(self.window._leave_deadline.isActive())
        # A late drop and a modal picker result are both discarded.
        drop = QDropEvent(QPointF(8, 100), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertFalse(drop.isAccepted())
        self.assertEqual(mime.reads, 0)
        self.assertFalse(self.window.add_files([str(self.file)]))
        self.window.start()
        self.assertIsNone(self.window.job)
        self.window.fail_closed("Repeated lock signal")
        self.window.close()
        self.app.processEvents()
        self.assertEqual(exits, ["exit"])

    def test_lock_waits_for_real_qprocess_cancellation_before_exiting(self):
        from PySide6.QtCore import QProcess
        exits = []
        self.window.bind_exit(lambda: exits.append("exit"))
        proc = QProcess(self.window)
        self.window.job = proc
        proc.finished.connect(lambda *_: self.window.complete(proc))
        # A real child delays its SIGTERM exit until cancellation cleanup ends.
        proc.start(sys.executable, ["-c", "import signal,time,sys; signal.signal(signal.SIGTERM, lambda *_: (time.sleep(.18),sys.exit(0))); print('ready',flush=True);time.sleep(30)"])
        self.assertTrue(proc.waitForStarted(2000))
        self.assertTrue(proc.waitForReadyRead(2000))
        self.window.fail_closed("Screen lock with running tool")
        self.assertTrue(self.window.isHidden())
        self.assertFalse(self.window.acceptDrops())
        self.assertIs(self.window.job, proc)
        self.window.close()  # do not interrupt the worker cleanup with another SIGTERM
        self.assertEqual(exits, [])
        for _ in range(90):
            QTest.qWait(20)
            if exits:
                break
        self.assertIsNone(self.window.job)
        self.assertEqual(exits, ["exit"])

    def test_unexpected_configure_fails_closed(self):
        self.assertTrue(self.enter(self.mime()).isAccepted())
        self.confirm_width(300)
        self.assertEqual(self.window._edge_state, "failed")
        self.assertTrue(self.window.isHidden())

    def test_missing_configure_times_out_without_showing_content(self):
        self.assertTrue(self.enter(self.mime()).isAccepted())
        self.assertFalse(self.window._full_page.isVisible())
        self.window._transition_deadline.start(1)
        QTest.qWait(20)
        self.assertEqual(self.window._edge_state, "failed")
        self.assertTrue(self.window.isHidden())

    def test_failed_resize_request_never_exposes_panel(self):
        self.window.bind_edge_resize(lambda _: False)
        self.assertFalse(self.enter(self.mime()).isAccepted())
        self.assertEqual(self.window._edge_state, "failed")
        self.assertTrue(self.window.isHidden())


try:
    from PySide6.QtCore import SLOT
    from PySide6.QtDBus import QDBusConnection, QDBusMessage
    from pentad_tools.kde_edge_lock import KdeLockGuard
except ImportError:
    KdeLockGuard = None


@unittest.skipUnless(KdeLockGuard, "Requires QtDBus")
class LockGuardTests(unittest.TestCase):
    def test_known_unlocked_and_lock_signal_disables_once(self):
        calls = []
        class Signal:
            def connect(self, callback):
                self.callback = callback
        class Watcher:
            def __init__(self, *args):
                self.serviceOwnerChanged = Signal()
            def addWatchedService(self, service):
                calls.append(("watch", service))
        class Bus:
            def isConnected(self): return True
            def connect(self, service, path, interface, signal, *args):
                assert isinstance(args[-1], str)
                calls.append((service, path, interface, signal)); return True
            def call(self, query, mode, timeout):
                calls.append(("call", query.member(), timeout))
                class Reply:
                    def type(self): return QDBusMessage.MessageType.ReplyMessage
                    def arguments(self): return [False]
                return Reply()
        disabled = []
        guard = KdeLockGuard(disabled.append)
        self.assertTrue(guard.start(Bus(), Watcher))
        self.assertEqual([x[-1] for x in calls if len(x)==4], ["ActiveChanged", "AboutToLock"])
        self.assertIn(("call", "GetActive", 1000), calls)
        guard.activeChanged(False)
        self.assertEqual(disabled, [])
        guard.aboutToLock()
        guard.activeChanged(True)
        self.assertEqual(len(disabled), 1)

    def test_real_binding_accepts_qt_slot_syntax_on_disconnected_bus(self):
        # Invalid named connection does not access the live compositor/session bus.
        bus = QDBusConnection("pentad-unconnected-proof")
        self.assertFalse(bus.isConnected())
        guard = KdeLockGuard(lambda _: None)
        self.assertFalse(bus.connect("org.freedesktop.ScreenSaver", "/ScreenSaver",
            "org.freedesktop.ScreenSaver", "ActiveChanged", guard, SLOT("activeChanged(bool)")))

    def test_disconnected_or_changed_service_fails_closed(self):
        class Disconnected:
            def isConnected(self): return False
        disabled = []
        guard = KdeLockGuard(disabled.append)
        self.assertFalse(guard.start(Disconnected()))
        guard.ownerChanged("unrelated", "a", "b")
        self.assertEqual(disabled, [])
        guard.ownerChanged("org.freedesktop.ScreenSaver", ":1.1", "")
        self.assertEqual(len(disabled), 1)
