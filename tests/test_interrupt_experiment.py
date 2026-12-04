"""Local output safety checks; real PG semantics are asserted by the verify CLI."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.interrupt_resume import ExperimentError, execute, publish, read_manifest


class InterruptOutputTests(TestCase):
    def test_same_content_is_not_written_twice(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertTrue(publish(root, "report\n"))
            output = root / "outputs/report.md"
            before = output.stat()
            self.assertFalse(publish(root, "report\n"))
            after = output.stat()
            self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
            self.assertEqual(output.read_text(), "report\n")

    def test_different_content_is_not_silently_overwritten(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            publish(root, "original\n")
            with self.assertRaisesRegex(ExperimentError, "differs"):
                publish(root, "replacement\n")
            self.assertEqual((root / "outputs/report.md").read_text(), "original\n")

    def test_start_refuses_existing_directory_before_connecting(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            sentinel = root / "user-report.md"
            sentinel.write_text("keep")
            with self.assertRaises(FileExistsError):
                execute("start", root, "unsafe", "approve", False)
            self.assertEqual(list(root.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_text(), "keep")

    def test_manifest_rejects_non_experiment_schema_and_moved_workspace(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "experiment.json"
            path.write_text(json.dumps({"schema": "public", "workspace": str(root)}))
            with self.assertRaisesRegex(ExperimentError, "schema"):
                read_manifest(root)
            path.write_text(json.dumps({"schema": "ir_" + "a" * 32, "workspace": "/other"}))
            with self.assertRaisesRegex(ExperimentError, "binding"):
                read_manifest(root)
