from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.setup_environment import locked_versions, prepare

ROOT = Path(__file__).resolve().parents[1]


class EnvironmentSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lock = self.root / "requirements-windows-py310.lock"
        self.lock.write_text((ROOT / self.lock.name).read_text(encoding="utf-8"), encoding="utf-8")

    def test_lock_requires_exact_versions_and_sha256(self):
        self.assertGreater(len(locked_versions(self.lock)), 40)
        self.lock.write_text("requests>=2\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            locked_versions(self.lock)

    def test_existing_environment_is_never_overwritten(self):
        target = self.root / ".venv"
        target.mkdir()
        marker = target / "sentinel"
        marker.write_text("preserve")
        with patch("scripts.setup_environment.venv.EnvBuilder") as builder, self.assertRaises(FileExistsError):
            prepare(self.root, target)
        builder.assert_not_called()
        self.assertEqual("preserve", marker.read_text())

    def test_new_environment_installs_only_locked_wheels_with_hash_validation(self):
        wheelhouse = self.root / "wheels"
        wheelhouse.mkdir()
        with patch("scripts.setup_environment.venv.EnvBuilder") as builder, patch("scripts.setup_environment.run") as run:
            prepare(self.root, self.root / "new-env", wheelhouse=wheelhouse)
        builder.return_value.create.assert_called_once()
        command = run.call_args_list[0].args[0]
        for flag in ("--require-hashes", "--only-binary=:all:", "--no-index", "--find-links"):
            self.assertIn(flag, command)

    def test_check_mode_never_installs_or_creates_environment(self):
        target = self.root / "existing-env"
        python = target / "Scripts/python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        with patch("scripts.setup_environment.venv.EnvBuilder") as builder, patch("scripts.setup_environment.run") as run:
            prepare(self.root, target, check=True)
        builder.assert_not_called()
        self.assertFalse(any("install" in call.args[0] for call in run.call_args_list))

    def test_unsupported_python_is_rejected_before_changes(self):
        with patch("scripts.setup_environment.sys.version_info", (3, 11)), patch("scripts.setup_environment.venv.EnvBuilder") as builder:
            with self.assertRaises(RuntimeError):
                prepare(self.root, self.root / "env")
        builder.assert_not_called()

    def test_models_and_results_cannot_be_used_as_installation_target(self):
        with patch("scripts.setup_environment.venv.EnvBuilder") as builder:
            for folder in ("models", "tools", "output"):
                with self.subTest(folder=folder), self.assertRaises(ValueError):
                    prepare(self.root, self.root / folder / "environment")
        builder.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
