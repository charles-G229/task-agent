import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from enterprise_agent.workspace import Workspace, WorkspaceError


class WorkspaceTests(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name)
        self.root = self.parent / "workspace"
        self.root.mkdir()
        self.workspace = Workspace(self.root)
        (self.root / "notes.md").write_text("指标说明\n收入来自 CSV\n", encoding="utf-8")
        (self.root / "sales.csv").write_text("month,revenue\nJan,12\n", encoding="utf-8")
        (self.root / "nested").mkdir()
        (self.root / "nested" / "details.txt").write_text("收入补充说明\n", encoding="utf-8")
        self.outside = self.parent / "outside.txt"
        self.outside.write_text("outside secret", encoding="utf-8")

    def test_constructor_requires_existing_directory(self) -> None:
        for path in (self.parent / "missing", self.outside):
            with self.subTest(path=path), self.assertRaises((WorkspaceError, OSError)):
                Workspace(path)

    def test_list_files_and_limit(self) -> None:
        result = self.workspace.list_files()
        entries = {entry["path"]: entry["kind"] for entry in result["entries"]}
        self.assertEqual(entries, {"notes.md": "file", "sales.csv": "file", "nested": "directory"})
        self.assertFalse(result["truncated"])
        limited = self.workspace.list_files(limit=1)
        self.assertEqual(len(limited["entries"]), 1)
        self.assertTrue(limited["truncated"])
        self.assertEqual(
            self.workspace.list_files("nested")["entries"],
            [{"path": "nested/details.txt", "kind": "file"}],
        )

    def test_read_paginates_by_characters(self) -> None:
        first = self.workspace.read_file("notes.md", max_chars=3)
        self.assertEqual(first["content"], "指标说")
        self.assertEqual(first["offset"], 0)
        self.assertEqual(first["next_offset"], 3)
        self.assertFalse(first["eof"])
        second = self.workspace.read_file("notes.md", offset=3)
        self.assertEqual(first["content"] + second["content"], "指标说明\n收入来自 CSV\n")
        self.assertTrue(second["eof"])

    def test_search_filenames_contents_and_limit(self) -> None:
        names = self.workspace.search_files("sales")
        self.assertTrue(
            any(
                match["path"] == "sales.csv" and match["line"] is None for match in names["matches"]
            )
        )
        result = self.workspace.search_files("收入")
        matches = {(match["path"], match["line"]) for match in result["matches"]}
        self.assertEqual(matches, {("notes.md", 2), ("nested/details.txt", 1)})
        self.assertFalse(result["truncated"])
        limited = self.workspace.search_files("收入", limit=1)
        self.assertEqual(len(limited["matches"]), 1)
        self.assertTrue(limited["truncated"])

    def test_search_bounds_match_text_and_skips_unreadable_files(self) -> None:
        (self.root / "long.txt").write_text("needle " + "a" * 1000, encoding="utf-8")
        (self.root / "invalid.txt").write_bytes(b"\xff\xfe")
        (self.root / "image.png").write_bytes(b"\x89PNG\x00")
        result = self.workspace.search_files("needle")
        self.assertEqual(len(result["matches"]), 1)
        self.assertLessEqual(len(result["matches"][0]["text"]), 240)
        self.assertGreaterEqual(result["skipped"], 2)

    def test_search_budget_exhaustion_reports_partial_results(self) -> None:
        directory = self.root / "budget"
        directory.mkdir()
        for name in ("a.txt", "b.txt"):
            (directory / name).write_text("needle\n", encoding="utf-8")
        for name in ("first", "second"):
            child = directory / name
            child.mkdir()
            (child / "extra.txt").write_text("needle\n", encoding="utf-8")
        budgets = [
            ("MAX_SEARCH_FILES", 1, 1, 1),
            ("MAX_SCAN_ENTRIES", 1, 1, 1),
            ("MAX_SEARCH_DIRECTORIES", 1, 2, 2),
            ("MAX_SEARCH_BYTES", 7, 2, 1),
        ]
        for name, budget, max_scanned, max_matches in budgets:
            with self.subTest(budget=name), patch(f"enterprise_agent.workspace.{name}", budget):
                result = self.workspace.search_files("needle", path="budget")
                self.assertTrue(result["truncated"])
                self.assertLessEqual(result["scanned_files"], max_scanned)
                self.assertLessEqual(len(result["matches"]), max_matches)

    def test_search_finds_filenames_when_contents_cannot_be_read(self) -> None:
        contents = {
            "needle.pdf": b"%PDF-1.7\xff",
            "needle-invalid.txt": b"\xff\xfe",
            "needle-large.txt": b"a" * (1024 * 1024 + 1),
        }
        for name, data in contents.items():
            (self.root / name).write_bytes(data)
        result = self.workspace.search_files("needle")
        self.assertEqual(
            {(match["path"], match["line"]) for match in result["matches"]},
            {(name, None) for name in contents},
        )
        self.assertGreaterEqual(result["skipped"], len(contents))
        self.assertFalse(result["truncated"])

    def test_invalid_arguments_and_missing_files(self) -> None:
        cases: list[tuple[str, Callable[[], object]]] = [
            ("missing file", lambda: self.workspace.read_file("missing.txt")),
            ("read directory", lambda: self.workspace.read_file("nested")),
            ("list file", lambda: self.workspace.list_files("notes.md")),
            ("negative offset", lambda: self.workspace.read_file("notes.md", offset=-1)),
            ("zero read size", lambda: self.workspace.read_file("notes.md", max_chars=0)),
            ("large read size", lambda: self.workspace.read_file("notes.md", max_chars=16001)),
            ("zero list limit", lambda: self.workspace.list_files(limit=0)),
            ("large list limit", lambda: self.workspace.list_files(limit=101)),
            ("empty search", lambda: self.workspace.search_files("")),
            ("long search", lambda: self.workspace.search_files("a" * 201)),
            ("zero search limit", lambda: self.workspace.search_files("收入", limit=0)),
            ("large search limit", lambda: self.workspace.search_files("收入", limit=21)),
        ]
        for name, operation in cases:
            with self.subTest(case=name), self.assertRaises((WorkspaceError, OSError)):
                operation()

    def test_paths_cannot_escape_workspace(self) -> None:
        for path in (str(self.outside), "../outside.txt"):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.workspace.read_file(path)
        for path in (str(self.parent), ".."):
            with self.subTest(path=path):
                with self.assertRaises(WorkspaceError):
                    self.workspace.list_files(path)
                with self.assertRaises(WorkspaceError):
                    self.workspace.search_files("secret", path=path)
        for path in (str(self.parent / "created.txt"), "../created.txt"):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.workspace.write_file(path, "forbidden")
        self.assertFalse((self.parent / "created.txt").exists())

    def test_symlink_escape_and_directory_loop(self) -> None:
        (self.root / "outside.txt").symlink_to(self.outside)
        (self.root / "outside_dir").symlink_to(self.parent, target_is_directory=True)
        (self.root / "nested" / "loop").symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(WorkspaceError):
            self.workspace.read_file("outside.txt")
        with self.assertRaises(WorkspaceError):
            self.workspace.list_files("outside_dir")
        result = self.workspace.search_files("secret")
        self.assertEqual(result["matches"], [])
        self.assertGreaterEqual(result["skipped"], 1)
        self.assertLessEqual(result["scanned_files"], 3)

    def test_fifo_is_rejected_without_opening_for_read(self) -> None:
        fifo = self.root / "pipe.txt"
        os.mkfifo(fifo)
        with self.assertRaises(WorkspaceError):
            self.workspace.read_file("pipe.txt")
        result = self.workspace.search_files("secret")
        self.assertEqual(result["matches"], [])
        self.assertGreaterEqual(result["skipped"], 1)

    def test_rejects_unsupported_binary_invalid_utf8_and_oversized_files(self) -> None:
        files = {
            "image.png": b"PNG",
            "invalid.txt": b"\xff\xfe",
            "binary.txt": b"abc\x00def",
            "large.txt": b"a" * (1024 * 1024 + 1),
        }
        for path, content in files.items():
            (self.root / path).write_bytes(content)
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.workspace.read_file(path)

    def test_write_creates_output_and_requires_explicit_overwrite(self) -> None:
        result = self.workspace.write_file("outputs/reports/summary.md", "报告\n")
        target = self.root / "outputs/reports/summary.md"
        self.assertEqual(result["path"], "outputs/reports/summary.md")
        self.assertEqual(result["bytes_written"], len("报告\n".encode()))
        self.assertFalse(result["overwritten"])
        self.assertEqual(target.read_text(encoding="utf-8"), "报告\n")
        with self.assertRaises((WorkspaceError, FileExistsError)):
            self.workspace.write_file("outputs/reports/summary.md", "replacement")
        self.assertEqual(target.read_text(encoding="utf-8"), "报告\n")
        updated = self.workspace.write_file(
            "outputs/reports/summary.md", "replacement", overwrite=True
        )
        self.assertTrue(updated["overwritten"])
        self.assertEqual(target.read_text(encoding="utf-8"), "replacement")

    def test_write_rejects_input_paths_and_invalid_content(self) -> None:
        for path, content in (
            ("notes.md", "changed"),
            ("outputs/../notes.md", "changed"),
            ("outputs/script.py", "print('hello')"),
            ("outputs/binary.txt", "abc\x00def"),
            ("outputs/large.txt", "数" * (1024 * 1024 // 3 + 1)),
        ):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.workspace.write_file(path, content, overwrite=True)
        self.assertEqual(
            (self.root / "notes.md").read_text(encoding="utf-8"), "指标说明\n收入来自 CSV\n"
        )

    def test_output_symlinks_cannot_redirect_writes(self) -> None:
        outputs = self.root / "outputs"
        outputs.mkdir()
        (outputs / "outside").symlink_to(self.parent, target_is_directory=True)
        (outputs / "input.txt").symlink_to(self.root / "notes.md")
        for path in ("outputs/outside/new/report.md", "outputs/input.txt"):
            with self.subTest(path=path), self.assertRaises(WorkspaceError):
                self.workspace.write_file(path, "forbidden", overwrite=True)
        self.assertFalse((self.parent / "new").exists())
        self.assertEqual(
            (self.root / "notes.md").read_text(encoding="utf-8"), "指标说明\n收入来自 CSV\n"
        )

    def test_failed_atomic_replace_preserves_file_and_cleans_temporary_file(self) -> None:
        self.workspace.write_file("outputs/report.md", "original")
        outputs = self.root / "outputs"
        with patch("enterprise_agent.workspace.os.replace", side_effect=OSError("disk failure")):
            with self.assertRaises(OSError):
                self.workspace.write_file("outputs/report.md", "updated", overwrite=True)
        self.assertEqual((outputs / "report.md").read_text(encoding="utf-8"), "original")
        self.assertEqual([path.name for path in outputs.iterdir()], ["report.md"])

    def test_concurrent_default_writes_publish_only_one_complete_file(self) -> None:
        barrier = Barrier(4)

        def publish(index: int) -> bool:
            barrier.wait(timeout=5)
            try:
                self.workspace.write_file("outputs/report.md", str(index) * 1000)
            except (WorkspaceError, FileExistsError):
                return False
            return True

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(publish, range(4)))
        self.assertEqual(sum(results), 1)
        actual = (self.root / "outputs/report.md").read_text(encoding="utf-8")
        self.assertIn(actual, [str(index) * 1000 for index in range(4)])
        self.assertEqual([path.name for path in (self.root / "outputs").iterdir()], ["report.md"])
