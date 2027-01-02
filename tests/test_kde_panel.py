import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from pentad_tools.kde_panel import ABI_PACKAGES, parse_abi_inventory, probe, runtime_error, session_error, verified_abi_stamp


class Capability(unittest.TestCase):
    def test_platform_and_protocol_reject_offscreen_or_unsupported(self):
        base = {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1"}
        self.assertEqual(session_error(base), "")
        self.assertTrue(session_error({**base, "XDG_CURRENT_DESKTOP": "GNOME"}))
        self.assertTrue(session_error({**base, "QT_QPA_PLATFORM": "offscreen"}))
        self.assertTrue(session_error({**base, "WAYLAND_DISPLAY": ""}))
        self.assertTrue(probe(lambda *a, **k: subprocess.CompletedProcess(a, 0, "4\n", "")))
        self.assertFalse(probe(lambda *a, **k: subprocess.CompletedProcess(a, 0, "3\n", "")))
        self.assertFalse(probe(lambda *a, **k: subprocess.CompletedProcess(a, 3, "4\n", "")))
        self.assertFalse(probe(lambda *a, **k: subprocess.CompletedProcess(a, 0, "junk", "")))

    def test_runtime_rejects_bundled_qt_and_injected_library_paths(self):
        self.assertTrue(runtime_error("/tmp/Qt/lib", "6.12.1", "/tmp/PySide6", {}, ""))
        self.assertTrue(runtime_error("/usr/lib", "6.12.1", "/usr/lib/python/x", {"LD_LIBRARY_PATH": "/tmp"}, ""))
        self.assertTrue(runtime_error("/usr/lib", "6.12.1", "/usr/lib/python/x", {}, ""))

    def test_exact_native_distro_package_stamp(self):
        data = (b"qt6-base 6.12.1-2\nqt6-wayland 6.12.1-1\nlayer-shell-qt 6.8.4-1\n"
                b"pyside6 6.12.1-2\nshiboken6 6.12.1-2\n")
        self.assertEqual(parse_abi_inventory(data)["qt6-wayland"], "6.12.1-1")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "abi-stamp.txt")
            path.write_bytes(data)
            def run(args, **kwargs):
                self.assertEqual(args, ["/usr/bin/pacman", "-Q", *ABI_PACKAGES])
                self.assertEqual(kwargs["timeout"], 3)
                self.assertEqual(kwargs["env"], {"PATH": "/usr/bin", "LC_ALL": "C"})
                return subprocess.CompletedProcess(args, 0, data, b"")
            self.assertEqual(verified_abi_stamp(path, run), hashlib.sha256(data).hexdigest())
            # Same upstream Qt version, different distro revision must fail.
            cachy = data.replace(b"qt6-wayland 6.12.1-1\n", b"qt6-wayland 6.12.1-1.1\n")
            self.assertFalse(verified_abi_stamp(path, lambda *a, **k: subprocess.CompletedProcess(a, 0, cachy, b"")))
            self.assertFalse(verified_abi_stamp(path, lambda *a, **k: subprocess.CompletedProcess(a, 1, data, b"")))
            self.assertFalse(verified_abi_stamp(path, lambda *a, **k: subprocess.CompletedProcess(a, 0, data.splitlines()[0], b"")))
            path.write_bytes(data + b"qt6-base 6.12.1-2\n")
            self.assertFalse(verified_abi_stamp(path, run))
            path.unlink()
            self.assertFalse(verified_abi_stamp(path, run))

    def test_runtime_rejects_deleted_qt_mapping(self):
        # Package update could leave old library inode mapped with identical name.
        self.assertIn("replaced", runtime_error("/usr/lib", "6.12.1", "/usr/lib/python/x", {},
            "0-1 r-xp 0 0:0 12 /usr/lib/libQt6Core.so.6.12.1 (deleted)"))

    def test_real_cli_rejects_non_kde_without_showing_fallback(self):
        env = {**os.environ, "XDG_CURRENT_DESKTOP": "GNOME", "QT_QPA_PLATFORM": "offscreen"}
        result = subprocess.run([sys.executable, "-m", "pentad_tools", "kde-panel"], env=env,
                                capture_output=True, timeout=5, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires a Plasma Wayland session", result.stderr)
        self.assertIn("pentad-tools gui", result.stderr)


try:
    from PySide6.QtCore import QEvent, QEventLoop, QMimeData, QPoint, QPointF, QTimer, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from pentad_tools.kde_window import Sidebar
except ImportError:
    Sidebar = None


@unittest.skipUnless(Sidebar, "Requires GUI dependencies")
class SidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        cls.app = QApplication.instance() or QApplication(["kde-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.window = Sidebar()
        self.window.show()
        self.addCleanup(self.window.close)
        self.file = Path(self.temp.name, "report.txt")
        self.file.write_text("actual payload")

    def test_hover_never_requests_uri_data_and_drop_only_copies(self):
        class Mime(QMimeData):
            reads = 0
            def urls(self):
                self.reads += 1
                return super().urls()
        mime = Mime()
        mime.setUrls([QUrl.fromLocalFile(str(self.file))])
        point = QPoint(5, 5)
        enter = QDragEnterEvent(point, Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dragEnterEvent(enter)
        move = QDragMoveEvent(point, Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dragMoveEvent(move)
        self.assertTrue(enter.isAccepted() and move.isAccepted())
        self.assertEqual(mime.reads, 0)
        self.assertEqual(self.window.inputs.count(), 0)
        drop = QDropEvent(QPointF(point), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertEqual(mime.reads, 1)
        self.assertTrue(drop.isAccepted())
        self.assertEqual(drop.dropAction(), Qt.CopyAction)
        self.assertEqual(self.window.paths(), [self.file])
        self.assertEqual(self.file.read_text(), "actual payload")
        self.assertIsNone(self.window.job)

    def test_mixed_remote_offer_and_move_only_rejected(self):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.file)), QUrl("https://example.test/a")])
        drop = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertFalse(drop.isAccepted())
        self.assertEqual(self.window.inputs.count(), 0)
        mime.setUrls([QUrl.fromLocalFile(str(self.file))])
        move = QDropEvent(QPointF(5, 5), Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(move)
        self.assertFalse(move.isAccepted())
        self.assertEqual(self.window.inputs.count(), 0)

    def test_drop_on_visible_checksum_target_and_real_worker(self):
        import hashlib
        self.app.processEvents()
        row = self.window.catalog.rows["Checksum"]
        self.window.catalog.area.ensureWidgetVisible(row)
        self.app.processEvents()
        point = row.mapTo(self.window, row.rect().center())
        self.assertEqual(self.window.action_at(point)[0], "checksum")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.file))])
        drop = QDropEvent(QPointF(point), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.window.dropEvent(drop)
        self.assertTrue(drop.isAccepted())
        self.assertEqual(self.window.operation, "checksum")
        self.assertIsNone(self.window.job)
        result = []
        loop = QEventLoop()
        self.window.finished.connect(lambda answer: (result.append(answer), loop.quit()))
        self.window.start()
        QTimer.singleShot(10000, loop.quit)
        if not result:
            loop.exec()
        self.assertTrue(result and result[0]["ok"])
        self.assertIn(hashlib.sha256(self.file.read_bytes()).hexdigest(), result[0]["text"])
        self.assertEqual(self.file.read_text(), "actual payload")

    def test_passive_keyboard_only_acquired_on_explicit_click_and_released(self):
        events = []
        self.window.bind_keyboard(lambda enabled: events.append(enabled) or True)
        self.assertEqual(events, [])
        QTest.mouseClick(self.window.catalog.search, Qt.LeftButton)
        self.assertEqual(events, [True])
        QApplication.sendEvent(self.window, QEvent(QEvent.WindowDeactivate))
        self.assertEqual(events, [True, False])

    def test_escape_closes_sidebar(self):
        self.window.catalog.search.setFocus()
        QTest.keyClick(self.window.catalog.search, Qt.Key_Escape)
        self.app.processEvents()
        self.assertTrue(self.window.isHidden())
