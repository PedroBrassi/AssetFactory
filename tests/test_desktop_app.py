from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts.desktop_app import DesktopInstance, start


class DesktopAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = patch("services.settings.get_settings", return_value=SimpleNamespace(root=self.root))
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def launch_patches(self):
        guard = Mock()
        guard.acquire.return_value = True
        return guard, patch("scripts.desktop_app.DesktopInstance", return_value=guard)

    def test_gui_session_logs_output_and_restores_streams(self):
        guard, context = self.launch_patches()
        before_out, before_error = sys.stdout, sys.stderr
        def session(*args, **kwargs):
            print("session output")
            raise SystemExit(0)
        with context, patch("scripts.desktop_app.runpy.run_module", side_effect=session), \
                patch("scripts.desktop_app.ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID"):
            self.assertEqual(0, start(root=self.root))
        self.assertIs(before_out, sys.stdout)
        self.assertIs(before_error, sys.stderr)
        guard.close.assert_called_once()
        logs = list((self.root / "logs").glob("desktop_*.log"))
        self.assertEqual(1, len(logs))
        self.assertIn("session output", logs[0].read_text(encoding="utf-8"))

    def test_gui_failure_is_logged_and_reported(self):
        guard, context = self.launch_patches()
        with context, patch("scripts.desktop_app.runpy.run_module", side_effect=RuntimeError("startup failure")), \
                patch("scripts.desktop_app.show_message") as message, \
                patch("scripts.desktop_app.ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID"):
            self.assertEqual(1, start(root=self.root))
        message.assert_called_once()
        log = next((self.root / "logs").glob("desktop_*.log"))
        self.assertIn("startup failure", log.read_text(encoding="utf-8"))

    def test_duplicate_desktop_launch_does_not_open_another_window(self):
        guard, context = self.launch_patches()
        guard.acquire.return_value = False
        with context, patch("scripts.desktop_app.runpy.run_module") as run, patch("scripts.desktop_app.show_message") as message:
            self.assertEqual(0, start(root=self.root))
        run.assert_not_called()
        message.assert_called_once()

    def test_check_mode_does_not_launch_ui_or_acquire_mutex(self):
        guard, context = self.launch_patches()
        fake_ui = SimpleNamespace(MainWindow=object)
        with context, patch.dict(sys.modules, {"ui.main_window": fake_ui}), patch("scripts.desktop_app.runpy.run_module") as run:
            self.assertEqual(0, start(check=True, root=self.root))
        guard.acquire.assert_not_called()
        run.assert_not_called()

    def test_invalid_project_is_reported_in_check_without_dialog(self):
        with patch("services.settings.get_settings", return_value=SimpleNamespace(root=self.root / "other")), \
                patch("scripts.desktop_app.show_message") as message:
            self.assertEqual(1, start(check=True, root=self.root))
        message.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop mutex")
    def test_native_mutex_releases_after_session(self):
        first, second = DesktopInstance(self.root), DesktopInstance(self.root)
        try:
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
        finally:
            first.close()
            second.close()
        third = DesktopInstance(self.root)
        try:
            self.assertTrue(third.acquire())
        finally:
            third.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
