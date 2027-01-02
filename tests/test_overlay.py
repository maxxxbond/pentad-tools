import json, os, tempfile, threading, unittest
from unittest import mock
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pentad_tools import cli, instance, settings, surface
from pentad_tools.gui import Window
from pentad_tools.overlay import WIDTH, Overlay


class Sandbox(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        os.chmod(self.root, 0o700)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root), "XDG_RUNTIME_DIR": str(self.root)})
        env.start()
        self.addCleanup(env.stop)


class Settings(Sandbox):
    def test_defaults_save_and_damage(self):
        self.assertEqual(settings.load(), {"open": "panel", "appearance": "system"})
        self.assertTrue(settings.save(open="window"))
        self.assertTrue(settings.save(appearance="dark"))
        self.assertEqual(settings.load(), {"open": "window", "appearance": "dark"})
        for broken in ("", "[]", '{"open": 3, "appearance": "pink"}', "{"):
            settings.path().write_text(broken)
            self.assertEqual(settings.load(), settings.DEFAULTS)


class Instance(Sandbox):
    def test_second_launch_reaches_the_first_without_qt(self):
        self.assertFalse(instance.send([]))
        server = instance.listen()
        got = []
        reader = threading.Thread(target=lambda: got.append(instance.receive(server)))
        reader.start()
        with mock.patch("os.execv") as restart:
            self.assertEqual(cli.main(["gui", "notes.pdf"]), 0)
        restart.assert_not_called()
        reader.join()
        self.assertEqual(got, [[os.path.abspath("notes.pdf")]])
        instance.close(server)
        self.assertFalse(os.path.exists(instance.address()))

    def test_socket_left_by_a_crash_is_replaced(self):
        instance.listen().close()
        self.assertFalse(instance.send([]))
        server = instance.listen()
        self.assertIsNotNone(server)
        instance.close(server)

    def test_open_runtime_folder_is_refused(self):
        os.chmod(self.root, 0o755)
        self.assertEqual(instance.address(), "")
        self.assertIsNone(instance.listen())


class Choose(unittest.TestCase):
    def pick(self, env, layer=False, library=True, x11=False):
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(surface, "advertises", return_value=layer), \
                mock.patch.object(surface, "layer_library", return_value=library), \
                mock.patch.object(surface, "x11_ready", return_value=x11):
            return surface.choose(), os.environ.get("QT_QPA_PLATFORM")

    def test_surface_per_desktop(self):
        wayland = {"WAYLAND_DISPLAY": "wayland-0"}
        self.assertEqual(self.pick(wayland, layer=True, x11=True), ("layer", "wayland"))
        self.assertEqual(self.pick(wayland, x11=True), ("x11", "xcb"))
        self.assertEqual(self.pick(wayland, layer=True, library=None, x11=True), ("x11", "xcb"))
        self.assertEqual(self.pick(wayland), ("", None))
        self.assertEqual(self.pick({"DISPLAY": ":0"}, x11=True), ("x11", "xcb"))
        self.assertEqual(self.pick({"QT_QPA_PLATFORM": "offscreen"}, x11=True), ("", "offscreen"))
        self.assertEqual(self.pick({**wayland, "QT_QPA_PLATFORM": "wayland"}, x11=True), ("", "wayland"))


class LayerLibrary(unittest.TestCase):
    def test_only_the_qt_it_was_built_for(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder) / "libLayerShellQtInterface.so.6.6.4"
            library.touch()
            self.assertFalse(surface.built_for(library, "6.10.2"))
            (Path(folder) / "libQt6Core.so.6.10.2").touch()
            (Path(folder) / "libQt6Core.so.6").symlink_to("libQt6Core.so.6.10.2")
            self.assertTrue(surface.built_for(library, "6.10.2"))
            self.assertTrue(surface.built_for(library, "6.10.3"))
            self.assertFalse(surface.built_for(library, "6.12.1"))


class Panel(Sandbox):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.panel = Window((), settings.load())
        self.overlay = Overlay(self.panel, "x11", slide=0)
        quits = mock.patch.object(QApplication, "quit")
        self.quit = quits.start()
        self.addCleanup(quits.stop)
        self.assertTrue(self.overlay.open())
        QTest.qWait(60)

    def tearDown(self):
        self.panel.job = None
        self.overlay.close()
        self.overlay.deleteLater()
        QTest.qWait(1)

    def test_slides_in_at_the_left_edge_at_full_height(self):
        area = self.overlay.place()
        self.assertEqual(self.overlay.geometry().topLeft(), area.topLeft())
        self.assertEqual(self.overlay.height(), area.height())
        self.assertEqual((self.panel.x(), self.panel.width(), self.panel.height()), (0, WIDTH, area.height()))
        self.assertEqual(self.panel.title.text(), "Tools")
        self.assertTrue(self.panel.leave.isVisible())
        self.assertFalse(self.panel.back.isVisible())
        image = self.overlay.grab().toImage()
        self.assertEqual(image.pixelColor(1, 300).name(), self.panel.colors["surface"].lower())
        self.assertEqual(image.pixelColor(WIDTH-2, 1).alpha() < 255, True)

    def test_escape_steps_back_then_closes(self):
        self.panel.choose("pdf.merge")
        QTest.keyClick(self.panel, Qt.Key_Escape)
        self.assertEqual(self.panel.operation, "")
        self.assertTrue(self.overlay.isVisible())
        QTest.keyClick(self.panel, Qt.Key_Escape)
        QTest.qWait(40)
        self.assertFalse(self.overlay.isVisible())
        self.quit.assert_called()

    def test_running_job_hides_the_panel_and_its_end_brings_it_back(self):
        self.panel.job = object()
        self.overlay.leave()
        QTest.qWait(40)
        self.assertFalse(self.overlay.isVisible())
        self.quit.assert_not_called()
        self.panel.job = None
        self.panel.finished.emit({"ok": True})
        QTest.qWait(60)
        self.assertTrue(self.overlay.isVisible())
        self.assertEqual(self.panel.x(), 0)

    def test_second_launch_adds_files_or_closes(self):
        self.overlay.listen()
        file = self.root / "notes.pdf"
        file.write_bytes(b"%PDF-1.4")
        for files in ([str(file)], []):
            sender = threading.Thread(target=instance.send, args=(files,))
            sender.start()
            for _ in range(150):
                QTest.qWait(20)
                if self.panel.paths() == [file] if files else not self.overlay.isVisible():
                    break
            sender.join()
            if files:
                self.assertEqual(self.panel.paths(), [file])
                self.assertTrue(self.overlay.isVisible())
        self.assertFalse(self.overlay.isVisible())

    def test_qr_code_stays_in_the_panel(self):
        self.panel.create_qr()
        self.assertFalse(self.panel.code.isWindow())
        self.assertFalse(self.panel.page.isVisible())
        self.assertEqual(self.panel.code.size(), self.panel.size())
        self.panel.code.close()
        self.assertIsNone(self.panel.code)
        self.assertTrue(self.panel.page.isVisible())

    def test_settings_are_kept_and_switch_to_the_window(self):
        asked = []
        self.panel.reopen.connect(asked.append)
        self.panel.use_theme("light")
        self.panel.open_as("panel")
        self.assertEqual(asked, [])
        self.panel.open_as("window")
        self.assertEqual(asked, ["window"])
        self.assertEqual(json.loads(settings.path().read_text()), {"open": "window", "appearance": "light"})


if __name__ == "__main__":
    unittest.main()
