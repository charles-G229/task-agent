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

from task_agent_devtools.dashboard import load_project, make_handler

ROOT = Path(__file__).resolve().parents[2]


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

    def test_handoff_endpoint_persists_and_isolated_failure(self) -> None:
        from task_agent_devtools.handoffs import Delivery, Handoffs

        state = self.root / "runs/coordination/handoffs.json"
        status, empty = self.request("/api/handoffs")
        self.assertEqual(status, 200)
        self.assertEqual(empty["entries"], [])
        store = Handoffs(state)
        delivery = Delivery(
            request_id="r",
            task_id="T",
            batch_id="B",
            attempt_id="A",
            owner="test",
            goal="goal",
            capability="capability",
            entrypoints=["local"],
            validation={"passed": [], "failed": [], "skipped": [], "not_run": ["remote"]},
            limitations=["offline"],
            next_step="review",
            evidence=["test"],
            execution="succeeded",
            scope_result="partial",
        )
        entry = store.publish(delivery)["entry"]
        store.hold(entry["id"], "policy restriction, not retried")
        status, data = self.request("/api/handoffs")
        self.assertEqual(status, 200)
        self.assertEqual(data["entries"][0]["notification"], "held_policy")
        self.assertEqual(data["entries"][0]["attempts"], [])
        state.write_text("broken")
        self.assertEqual(self.request("/api/handoffs")[0], 503)
        self.assertEqual(self.request("/api/project")[0], 200)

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

    def test_coordination_is_independent_and_never_serves_logs(self) -> None:
        status, empty = self.request("/api/coordination")
        self.assertEqual(status, 200)
        self.assertEqual(empty["batches"], [])
        directory = self.root / "runs/coordination"
        directory.mkdir(parents=True)
        state = directory / "state.json"
        state.write_text("{")
        self.assertEqual(self.request("/api/coordination")[0], 503)
        self.assertEqual(self.request("/api/project")[0], 200)
        state.write_text(json.dumps({"schema_version": 1, "updated_at": "test", "batches": []}))
        self.assertEqual(self.request("/api/coordination")[1]["updated_at"], "test")
        for path in ["/runs/coordination/state.json", "/runs/coordination/evidence/log.txt"]:
            self.assertEqual(self.request(path)[0], 404)
        state.unlink()
        state.symlink_to(self.root / ".env")
        self.assertEqual(self.request("/api/coordination")[0], 503)

    def test_duplicate_ids_are_rejected(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        record["tasks"].append(record["tasks"][0])
        path.write_text(json.dumps(record))
        self.assertEqual(self.request("/api/project")[0], 503)

    def test_legacy_records_have_explicit_unknown_defaults(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        record.pop("product_goal", None)
        for task in record["tasks"]:
            task.pop("user_action", None)
            task.pop("deferred_reason", None)
        for topic in record["learning"]:
            topic.pop("stage", None)
            topic.pop("engineering", None)
        path.write_text(json.dumps(record))
        status, data = self.request("/api/project")
        self.assertEqual(status, 200)
        self.assertIsNone(data["product_goal"])
        self.assertEqual(data["tasks"][0]["user_action"], "")
        self.assertEqual(data["tasks"][0]["deferred_reason"], "")
        self.assertEqual(data["learning"][0]["stage"], "待归类")
        self.assertEqual(data["learning"][0]["engineering"], "待核对")
        self.assertEqual(json.loads(path.read_text()), record)

    def test_independent_learning_and_deferred_metadata_roundtrip(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        record["product_goal"] = dict(record["goal"], title="独立产品目标")
        record["tasks"][0].update(
            status="待开始", user_action="核对产物", deferred_reason="等待用户安排时间"
        )
        record["learning"][0].update(
            stage="当前停留", status="理解待验收", engineering="自动化通过"
        )
        path.write_text(json.dumps(record))
        status, data = self.request("/api/project")
        self.assertEqual(status, 200)
        self.assertEqual(data["product_goal"]["title"], "独立产品目标")
        self.assertEqual(data["tasks"][0]["status"], "待开始")
        self.assertEqual(data["tasks"][0]["deferred_reason"], "等待用户安排时间")
        self.assertEqual(data["learning"][0]["status"], "理解待验收")
        self.assertEqual(data["learning"][0]["engineering"], "自动化通过")
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("/api/project")[1], data)

    def test_new_metadata_rejects_unknown_stage_and_wrong_types(self) -> None:
        path = self.root / "project/records.json"
        original = path.read_text()
        for key, bad_value in [("stage", "已完成"), ("engineering", True)]:
            record = json.loads(original)
            record["learning"][0][key] = bad_value
            path.write_text(json.dumps(record))
            self.assertEqual(self.request("/api/project")[0], 503)
        for key in ["user_action", "deferred_reason"]:
            record = json.loads(original)
            record["tasks"][0][key] = ["invalid"]
            path.write_text(json.dumps(record))
            self.assertEqual(self.request("/api/project")[0], 503)
        record = json.loads(original)
        record["product_goal"] = {"title": "incomplete"}
        path.write_text(json.dumps(record))
        self.assertEqual(self.request("/api/project")[0], 503)

    def test_frontend_module_is_allowlisted_without_exposing_tests(self) -> None:
        assets = self.root / "apps/dashboard"
        assets.mkdir(parents=True)
        (assets / "model.mjs").write_text("export const value = 1;")
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        try:
            connection.request("GET", "/model.mjs")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Content-Type"), "text/javascript; charset=utf-8")
            self.assertEqual(response.read(), b"export const value = 1;")
        finally:
            connection.close()
        self.assertEqual(self.request("/tests/model.test.mjs")[0], 404)

    def test_roadmap_defaults_do_not_infer_acceptance(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        fields = ["implementation", "validation", "experience", "source_refs"]
        for task in record["tasks"]:
            for key in [*fields, "milestone", "planning"]:
                task.pop(key, None)
            task.update(status="已完成", engineering="验证通过", learning="尚未讲解")
        for topic in record["learning"]:
            for key in [*fields, "topic", "curriculum", "next_step", "checked_at"]:
                topic.pop(key, None)
        path.write_text(json.dumps(record))
        status, data = self.request("/api/project")
        self.assertEqual(status, 200)
        self.assertEqual(data["tasks"][0]["milestone"], "未归类")
        self.assertEqual(data["tasks"][0]["planning"], "近期")
        self.assertEqual(data["tasks"][0]["learning"], "尚未讲解")
        for item in [data["tasks"][0], data["learning"][0]]:
            for key in fields[:3]:
                self.assertEqual(item[key], "待核对")
            self.assertEqual(item["source_refs"], [])
        for key in ["topic", "next_step", "checked_at"]:
            self.assertEqual(data["learning"][0][key], "")
        self.assertEqual(data["learning"][0]["curriculum"], [])
        self.assertEqual(json.loads(path.read_text()), record)

    def test_roadmap_dimensions_and_curriculum_survive_restart(self) -> None:
        path = self.root / "project/records.json"
        record = json.loads(path.read_text())
        dimensions = dict(implementation="已实现", validation="自动化通过", experience="待体验")
        record["tasks"][0].update(
            **dimensions,
            milestone="V0.2",
            planning="后续",
            learning="未讲解",
            source_refs=["docs/ROADMAP_AUDIT.md"],
        )
        record["learning"][0].update(
            **dimensions,
            topic="03",
            curriculum=["节点重入", "副作用位置"],
            next_step="设计中断实验",
            checked_at="2026-12-04T10:00:00+08:00",
            source_refs=["docs/PLAN.md"],
            status="理解待验收",
        )
        path.write_text(json.dumps(record))
        status, data = self.request("/api/project")
        self.assertEqual(status, 200)
        for section in ["tasks", "learning"]:
            for key, expected in record[section][0].items():
                self.assertEqual(data[section][0][key], expected)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("/api/project")[1], data)
        (self.root / "docs/ROADMAP_AUDIT.md").write_text("# 审计证据")
        self.assertEqual(
            self.request("/api/document?path=docs/ROADMAP_AUDIT.md"),
            (200, {"path": "docs/ROADMAP_AUDIT.md", "content": "# 审计证据"}),
        )

    def test_roadmap_types_and_planning_are_strict(self) -> None:
        path = self.root / "project/records.json"
        original = path.read_text()
        invalid = [
            ("tasks", "planning", "马上"),
            ("tasks", "milestone", 1),
            ("tasks", "source_refs", [1]),
            ("tasks", "implementation", True),
            ("learning", "curriculum", "课程"),
            ("learning", "topic", 3),
            ("learning", "checked_at", False),
            ("learning", "source_refs", [False]),
            ("learning", "validation", []),
            ("learning", "experience", 1),
        ]
        for section, key, bad in invalid:
            with self.subTest(section=section, key=key):
                record = json.loads(original)
                record[section][0][key] = bad
                path.write_text(json.dumps(record))
                self.assertEqual(self.request("/api/project")[0], 503)
