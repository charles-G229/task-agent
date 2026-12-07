"""Development tool resource roots must not depend on the Agent package."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from task_agent_devtools.paths import checkout_root


class CheckoutPathTests(TestCase):
    def test_editable_checkout_ignores_current_directory(self) -> None:
        with patch("pathlib.Path.cwd", return_value=Path("/unrelated")):
            self.assertEqual(checkout_root(), Path(__file__).resolve().parents[2])

    def test_standalone_package_rejects_nearby_project(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "project").mkdir()
            (root / "project/records.json").write_text("{}")
            installed = root / "site-packages/task_agent_devtools/paths.py"
            with patch("task_agent_devtools.paths.__file__", str(installed)):
                self.assertIsNone(checkout_root())
