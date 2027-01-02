"""Combined checkout: explicit adapter dispatch must never cross-contaminate."""
import contextlib
import io
import json
import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

from pentad_tools.cli import main


class CrossDesktopDispatch(unittest.TestCase):
    def setUp(self):
        self.gui = types.SimpleNamespace(launch=Mock(return_value=0))
        self.kde = types.SimpleNamespace(launch=Mock(return_value=0))
        self.mods = {"pentad_tools.gui": self.gui, "pentad_tools.kde_panel": self.kde}

    def test_explicit_standalone_does_not_dispatch_adapter_even_with_marker(self):
        with patch.dict(sys.modules, self.mods), patch.dict(os.environ,
                {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland",
                 "PENTAD_GNOME_ADAPTER": "1", "WAYLAND_SOCKET": "3"}, clear=True):
            self.assertEqual(main(["gui", "/tmp/synthetic.png"]), 0)
        self.gui.launch.assert_called_once_with(["/tmp/synthetic.png"], shell_panel=False)
        self.kde.launch.assert_not_called()

    def test_default_command_remains_standalone(self):
        with patch.dict(sys.modules, self.mods):
            self.assertEqual(main([]), 0)
        self.gui.launch.assert_called_once_with([], shell_panel=False)
        self.kde.launch.assert_not_called()

    def test_gnome_internal_gate_and_dispatch_are_separate(self):
        for env in ({}, {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
                    {"PENTAD_GNOME_ADAPTER": "1", "WAYLAND_SOCKET": "invalid"},
                    {"WAYLAND_SOCKET": "3"}):
            with self.subTest(env=env), patch.dict(sys.modules, self.mods), patch.dict(os.environ, env, clear=True), \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(main(["gnome-panel"]), 2)
                self.assertIn("must be launched", stderr.getvalue())
        self.gui.launch.assert_not_called(); self.kde.launch.assert_not_called()
        # Unit dispatch only: this marker does not itself prove a compositor-owned socket.
        with patch.dict(sys.modules, self.mods), patch.dict(os.environ,
                {"PENTAD_GNOME_ADAPTER": "1", "WAYLAND_SOCKET": "3"}, clear=True):
            self.assertEqual(main(["gnome-panel"]), 0)
        self.gui.launch.assert_called_once_with([], shell_panel=True)
        self.kde.launch.assert_not_called()

    def test_kde_flags_do_not_turn_into_gnome_panel(self):
        with patch.dict(sys.modules, self.mods), patch.dict(os.environ,
                {"PENTAD_GNOME_ADAPTER": "1", "WAYLAND_SOCKET": "3"}, clear=True):
            self.assertEqual(main(["kde-panel", "--edge"]), 0)
            self.assertEqual(main(["kde-panel", "--focus", "/tmp/synthetic.png"]), 0)
            self.assertEqual(main(["kde-panel"]), 0)
        self.gui.launch.assert_not_called()
        self.assertEqual(self.kde.launch.call_count, 3)
        self.assertEqual(self.kde.launch.call_args_list[0].kwargs, {"focus": False, "edge": True})
        self.assertEqual(self.kde.launch.call_args_list[1].args, (["/tmp/synthetic.png"],))
        self.assertEqual(self.kde.launch.call_args_list[1].kwargs, {"focus": True, "edge": False})
        self.assertEqual(self.kde.launch.call_args_list[2].kwargs, {"focus": False, "edge": False})

    def test_adapter_options_are_not_shared(self):
        for argv in (["gnome-panel", "--edge"], ["gnome-panel", "--focus"],
                     ["gui", "--edge"], ["kde-panel", "--focus", "--edge"]):
            with self.subTest(argv=argv), patch.dict(sys.modules, self.mods), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                main(argv)
            self.assertEqual(exc.exception.code, 2)
        self.gui.launch.assert_not_called(); self.kde.launch.assert_not_called()

    def test_headless_discovery_does_not_load_adapter(self):
        with patch.dict(sys.modules, self.mods), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["list"]), 0)
        body = json.loads(out.getvalue())
        self.assertEqual(body["protocol"], 1)
        self.assertEqual(len(body["operations"]), 9)
        self.gui.launch.assert_not_called(); self.kde.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
