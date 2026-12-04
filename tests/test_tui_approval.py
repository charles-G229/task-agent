"""Production graph/session/bridge approval tests, including real PG process restart."""

import json
import os
import subprocess
import sys
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Any, TextIO, cast
from unittest import TestCase, skipUnless
from uuid import uuid4

import psycopg
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from psycopg import sql
from psycopg.conninfo import make_conninfo

from task_agent.approval import MAX_APPROVAL_BYTES, ApprovalError, batch_request
from task_agent.bridge import Bridge
from task_agent.graph import build_graph
from task_agent.session import ChatSession
from task_agent.tools import build_tools
from task_agent.workspace import Workspace
from tests.approval_support import controlled_model


class ApprovalBridgeTests(TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.output = StringIO()
        self.session = ChatSession(
            graph=build_graph(
                controlled_model(),
                build_tools(Workspace(self.root)),
                checkpointer=InMemorySaver(),
                approval_required=True,
            ),
            workspace_root=self.root,
            trace_dir=self.root / "runs",
            recursion_limit=20,
            model_name="controlled",
            thread_id="approval-test",
            lock=lambda _: nullcontext(),
            list_sessions=lambda root, limit, offset: [],
            approval_required=True,
        )
        self.bridge = Bridge(self.output, self.session)
        self.addCleanup(self.bridge.close)

    def request(self, method: str, **params: object) -> list[dict[str, Any]]:
        before = len(self.output.getvalue().splitlines())
        self.bridge.handle({"version": 1, "request_id": method, "method": method, "params": params})
        with self.bridge.active_lock:
            active = self.bridge.active
        if active is not None and active.thread is not None:
            active.thread.join(5)
            self.assertFalse(active.thread.is_alive())
        return [json.loads(line) for line in self.output.getvalue().splitlines()[before:]]

    def test_pause_approve_and_duplicate_response(self) -> None:
        first = self.request("turn.start", text="write two reports")
        self.assertEqual(first[-1]["data"]["status"], "waiting_approval")
        self.assertFalse((self.root / "outputs").exists())
        self.assertFalse(any(row.get("event") == "tool.started" for row in first))
        self.assertTrue(any(row.get("event") == "turn.interrupted" for row in first))
        approval = first[-1]["data"]["approval"]
        state = self.request("session.state")[-1]["result"]
        self.assertEqual(state["approval"], approval)
        pause_trace = Path(first[-1]["data"]["trace_path"])
        self.assertEqual(
            json.loads(pause_trace.read_text().splitlines()[-1])["status"], "waiting_approval"
        )
        self.assertEqual(
            [
                row["node"]
                for row in map(json.loads, pause_trace.read_text().splitlines())
                if row["event"] == "node.enter"
            ],
            ["model", "approval_gate"],
        )
        decision = {key: approval[key] for key in ("thread_id", "interrupt_id", "batch_id")}
        resumed = self.request("approval.respond", **decision, approved=True)
        self.assertEqual(resumed[-1]["data"]["status"], "completed")
        self.assertIsNone(resumed[-1]["data"]["approval"])
        calls = [
            row["data"]["tool_call_id"] for row in resumed if row.get("event") == "tool.started"
        ]
        self.assertEqual(calls, ["write-1", "write-2"])
        resume_trace = Path(resumed[-1]["data"]["trace_path"])
        self.assertEqual(
            [
                row["node"]
                for row in map(json.loads, resume_trace.read_text().splitlines())
                if row["event"] == "node.enter"
            ],
            ["approval_gate", "tools", "model"],
        )
        files = list((self.root / "outputs").glob("*.md"))
        self.assertEqual(
            {path.name: path.read_text() for path in files},
            {"report-1.md": "Report 1\n", "report-2.md": "Report 2\n"},
        )
        before = {path.name: (path.read_text(), path.stat().st_mtime_ns) for path in files}
        repeated = self.request("approval.respond", **decision, approved=True)
        self.assertEqual(repeated[-1]["data"]["status"], "error")
        self.assertEqual(
            before, {path.name: (path.read_text(), path.stat().st_mtime_ns) for path in files}
        )

    def test_reject_bypasses_tools_and_returns_each_call_to_model(self) -> None:
        approval = self.request("turn.start", text="write")[-1]["data"]["approval"]
        decision = {key: approval[key] for key in ("thread_id", "interrupt_id", "batch_id")}
        rows = self.request("approval.respond", **decision, approved=False)
        self.assertEqual(rows[-1]["data"]["status"], "completed")
        self.assertFalse(any(row.get("event") == "tool.started" for row in rows))
        replies = [row["data"] for row in rows if row.get("event") == "tool.finished"]
        self.assertEqual({row["tool_call_id"] for row in replies}, {"write-1", "write-2"})
        self.assertTrue(all(row["status"] == "error" for row in replies))
        self.assertFalse((self.root / "outputs").exists())
        self.assertIn("拒绝", self.request("session.state")[-1]["result"]["messages"][-1]["text"])

    def test_pending_blocks_retry_new_turn_and_stale_or_invalid_decisions(self) -> None:
        approval = self.request("turn.start", text="write")[-1]["data"]["approval"]
        decision = {key: approval[key] for key in ("thread_id", "interrupt_id", "batch_id")}
        for method, params in [("turn.retry", {}), ("turn.start", {"text": "another"})]:
            self.request(method, **params)
            self.assertEqual(self.request("session.state")[-1]["result"]["approval"], approval)
        for field in ("thread_id", "interrupt_id", "batch_id"):
            altered = {**decision, field: "other"}
            rejected = self.request("approval.respond", **altered, approved=True)
            if field == "batch_id":
                self.assertIn("确认已过期", rejected[-1]["data"]["error"]["message"])
            self.assertEqual(self.request("session.state")[-1]["result"]["approval"], approval)
        for invalid in ("true", 1, None, "approve"):
            self.request("approval.respond", **decision, approved=invalid)
        self.assertFalse((self.root / "outputs").exists())
        self.assertEqual(self.request("session.state")[-1]["result"]["approval"], approval)

    def test_read_only_completes_without_approval(self) -> None:
        rows = self.request("turn.start", text="read-only")
        self.assertEqual(rows[-1]["data"]["status"], "completed")
        self.assertIsNone(rows[-1]["data"]["approval"])
        self.assertEqual(len([row for row in rows if row.get("event") == "tool.started"]), 1)
        self.assertFalse((self.root / "outputs").exists())

    def test_old_pending_tools_checkpoint_cannot_bypass_gate(self) -> None:
        self.session.graph.update_state(
            self.session.config(),
            {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "old-write",
                                "name": "write_file",
                                "args": {"path": "outputs/old.md", "content": "must not write"},
                            }
                        ],
                    )
                ],
                "workspace_root": str(self.root),
            },
            as_node="model",
        )
        self.assertEqual(self.session.snapshot().next, ("tools",))
        rows = self.request("turn.retry")
        self.assertEqual(rows[-1]["data"]["status"], "error")
        self.assertIn("旧会话", rows[-1]["data"]["error"]["message"])
        self.assertFalse((self.root / "outputs").exists())

    def test_unreviewable_payload_is_refused(self) -> None:
        with self.assertRaises(ApprovalError):
            batch_request(
                [
                    {
                        "id": "large",
                        "name": "write_file",
                        "args": {"content": "x" * MAX_APPROVAL_BYTES},
                    }
                ],
                "thread",
            )


class BridgeProcess:
    def __init__(
        self, environment: dict[str, str], log: TextIO, module: str = "tests.approval_support"
    ) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", module],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            bufsize=1,
            env=environment,
            cwd=Path(__file__).resolve().parents[1],
        )
        self.queue: Queue[dict[str, Any]] = Queue()
        self.records: list[dict[str, Any]] = []
        self.reader = Thread(target=self.read, daemon=True)
        self.reader.start()
        self.next()

    def read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.queue.put(json.loads(line))

    def next(self) -> dict[str, Any]:
        row = self.queue.get(timeout=15)
        self.records.append(row)
        return row

    def request(self, method: str, **params: object) -> dict[str, Any]:
        assert self.process.stdin is not None
        request_id = uuid4().hex
        self.process.stdin.write(
            json.dumps({"version": 1, "request_id": request_id, "method": method, "params": params})
            + "\n"
        )
        self.process.stdin.flush()
        while True:
            row = self.next()
            if row.get("request_id") == request_id and row["type"] == "response":
                if not row["ok"]:
                    raise AssertionError(row["error"])
                return cast(dict[str, Any], row["result"])

    def finish(self) -> dict[str, Any]:
        while True:
            row = self.next()
            if row.get("event") == "turn.finished":
                return cast(dict[str, Any], row["data"])

    def close(self) -> None:
        if self.process.poll() is None:
            self.request("shutdown")
            self.process.wait(timeout=10)
        if self.process.stdin:
            self.process.stdin.close()
        if self.process.stdout:
            self.process.stdout.close()
        self.reader.join(2)


@skipUnless(os.environ.get("AGENT_TEST_DATABASE_URL"), "需要真实PostgreSQL测试配置")
class ApprovalPostgresTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.schema = "approval_test_" + uuid4().hex
        self.connection = psycopg.connect(os.environ["AGENT_TEST_DATABASE_URL"], autocommit=True)
        self.addCleanup(self.connection.close)
        self.connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.cleanup_schema)
        self.environment = dict(os.environ)
        self.environment["AGENT_DATABASE_URL"] = make_conninfo(
            os.environ["AGENT_TEST_DATABASE_URL"], options=f"-c search_path={self.schema}"
        )
        self.log = (self.root / "bridge.log").open("w")
        self.addCleanup(self.log.close)

    def cleanup_schema(self) -> None:
        self.connection.execute(
            sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema))
        )

    def test_paused_process_exit_reopen_then_approve(self) -> None:
        first = BridgeProcess(self.environment, self.log)
        self.addCleanup(first.close)
        initial = first.request(
            "initialize", workspace=str(self.root), trace_dir=str(self.root / "runs")
        )
        first.request("turn.start", text="write two reports")
        stopped = first.finish()
        self.assertEqual(stopped["status"], "waiting_approval")
        self.assertFalse((self.root / "outputs").exists())
        first.close()
        second = BridgeProcess(self.environment, self.log)
        self.addCleanup(second.close)
        restored = second.request(
            "initialize",
            workspace=str(self.root),
            trace_dir=str(self.root / "runs"),
            thread_id=initial["thread_id"],
        )
        self.assertEqual(restored["approval"], stopped["approval"])
        approval = restored["approval"]
        second.request(
            "approval.respond",
            approved=True,
            **{key: approval[key] for key in ("thread_id", "interrupt_id", "batch_id")},
        )
        finished = second.finish()
        self.assertEqual(finished["status"], "completed")
        self.assertFalse(finished["pending"])
        self.assertEqual((self.root / "outputs/report-1.md").read_text(), "Report 1\n")
        self.assertEqual((self.root / "outputs/report-2.md").read_text(), "Report 2\n")
        self.assertEqual(
            len([row for row in second.records if row.get("event") == "tool.started"]), 2
        )
