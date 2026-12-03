"""Dashboard persistence and HTTP disclosure boundaries."""

import json
import shutil
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from task_agent.dashboard import load_project, make_handler

ROOT = Path(__file__).resolve().parents[1]


class DashboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "project").mkdir()
        shutil.copyfile(ROOT / "project/records.json", self.root / "project/records.json")
        (self.root / "docs").mkdir()
        (self.root / "docs/PLAN.md").write_text("# Plan\nSafe source")
        (self.root / ".env").write_text("NEVER_EXPOSE_SECRET")
        self.server: ThreadingHTTPServer
        self.thread: threading.Thread
        self.start_server()
        self.addCleanup(self.stop_server)

    def start_server(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.root))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path: str, host: str | None = None) -> tuple[int, Any]:
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Host": host} if host else {}
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_update_and_restart_preserve_disk_record(self) -> None:
        self.assertEqual(self.request("/api/project")[0], 200)
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        record["goal"]["title"] = "已保存的更新"
        replacement = path.with_suffix(".tmp")
        replacement.write_text(json.dumps(record))
        replacement.replace(path)
        self.assertEqual(self.request("/api/project")[1]["goal"]["title"], "已保存的更新")
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("/api/project")[1]["goal"]["title"], "已保存的更新")

    def test_bad_data_fails_closed_then_recovers(self) -> None:
        path = self.root / "project/records.json"
        record = path.read_text()
        for bad in ["{", "{}", record.replace("待验收", "invalid")]:
            path.write_text(bad)
            status, body = self.request("/api/project")
            self.assertEqual(status, 503)
            self.assertNotIn("NEVER_EXPOSE_SECRET", str(body))
        path.write_text(record)
        self.assertEqual(self.request("/api/project")[0], 200)

    def test_sources_and_arbitrary_paths(self) -> None:
        status, body = self.request("/api/document?path=docs/PLAN.md")
        self.assertEqual(status, 200)
        self.assertEqual(body["content"], "# Plan\nSafe source")
        for path in [
            "/.env",
            "/api/document?path=.env",
            "/api/document?path=../.env",
            "/api/document?path=docs/%2e%2e/.env",
            "/src/task_agent/config.py",
            "/project/records.json",
            "/runs/test.jsonl",
            "/api_key",
        ]:
            status, body = self.request(path)
            self.assertEqual(status, 404)
            self.assertNotIn("NEVER_EXPOSE_SECRET", str(body))

    def test_symlinks_and_size_are_rejected(self) -> None:
        path = self.root / "docs/PLAN.md"
        path.unlink()
        path.symlink_to(self.root / ".env")
        self.assertEqual(self.request("/api/document?path=docs/PLAN.md")[0], 503)
        path.unlink()
        path.write_text("x" * (2 * 1024 * 1024 + 1))
        self.assertEqual(self.request("/api/document?path=docs/PLAN.md")[0], 503)

    def test_empty_lists_and_unknown_host(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        for key in ["tasks", "daily", "conversations", "artifacts", "learning"]:
            record[key] = []
        path.write_text(json.dumps(record))
        self.assertEqual(load_project(self.root).tasks, [])
        self.assertEqual(self.request("/api/project")[0], 200)
        self.assertEqual(self.request("/api/project", "attacker.invalid")[0], 403)

    def test_duplicate_ids_are_rejected(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        record["tasks"].append(record["tasks"][0])
        path.write_text(json.dumps(record))
        self.assertEqual(self.request("/api/project")[0], 503)
