"""Catch checkout resource regressions when the source layout changes."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from task_agent.paths import checkout_root


class CheckoutPathTests(TestCase):
    def test_source_checkout_is_independent_of_working_directory(self) -> None:
        expected = Path(__file__).resolve().parents[1]
        with patch("pathlib.Path.cwd", return_value=Path("/unrelated/workspace")):
            self.assertEqual(checkout_root(), expected)
        self.assertTrue((expected / "apps/tui/package.json").is_file())

    def test_installed_package_does_not_use_a_nearby_checkout(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").write_text("", encoding="utf-8")
            installed = root / "site-packages/task_agent/paths.py"
            with patch("task_agent.paths.__file__", str(installed)):
                self.assertIsNone(checkout_root())
