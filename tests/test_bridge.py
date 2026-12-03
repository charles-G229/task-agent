"""Bridge regressions use controlled models and in-memory checkpoints."""

import json
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import Any
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from task_agent.bridge import ActiveTurn, Bridge, message_view, serve
from task_agent.graph import build_graph
from task_agent.session import ChatSession
from task_agent.tools import build_tools
from task_agent.workspace import Workspace
from tests.test_streaming import ChunkedModel


class BridgeTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = StringIO()
        self.workspace = Workspace(self.root)
        self.model = FakeMessagesListChatModel(responses=[AIMessage(content="已完成")])
        self.lock_held = Event()
        self.session = self.make_session(self.model)
        self.bridge = Bridge(self.output, self.session)
        self.addCleanup(self.bridge.close)

    @contextmanager
    def lock(self, thread_id: str) -> Iterator[None]:
        self.assertFalse(self.lock_held.is_set())
        self.lock_held.set()
        try:
            yield
        finally:
            self.lock_held.clear()

    def make_session(self, model: BaseChatModel) -> ChatSession:
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        return ChatSession(
            graph=build_graph(wrapper, build_tools(self.workspace), checkpointer=InMemorySaver()),
            workspace_root=self.root,
            trace_dir=self.root / "runs",
            recursion_limit=16,
            model_name="test",
            thread_id="first",
            lock=self.lock,
            list_sessions=lambda root, limit, offset: [],
        )

    def request(self, method: str, **params: object) -> None:
        self.bridge.handle({"version": 1, "request_id": method, "method": method, "params": params})

    def records(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def join_turn(self) -> None:
        with self.bridge.active_lock:
            active = self.bridge.active
        if active is not None and active.thread is not None:
            active.thread.join(5)
            self.assertFalse(active.thread.is_alive(), "Controlled model did not finish")

    def test_turn_uses_graph_and_emits_complete_messages_without_terminal_prints(self) -> None:
        stdout = StringIO()
        with redirect_stdout(stdout):
            self.request("turn.start", text="检查文件")
            self.join_turn()
        self.assertEqual(stdout.getvalue(), "")
        records = self.records()
        self.assertTrue(records[0]["result"]["accepted"])
        self.assertEqual(records[-1]["event"], "turn.finished")
        self.assertEqual(records[-1]["data"]["status"], "completed")
        self.assertFalse(records[-1]["data"]["pending"])
        self.assertFalse(self.lock_held.is_set())
        self.request("session.state")
        state = self.records()[-1]["result"]
        self.assertEqual([item["role"] for item in state["messages"]], ["user", "assistant"])
        self.assertEqual(state["messages"][-1]["text"], "已完成")
        self.assertTrue(Path(records[-1]["data"]["trace_path"]).is_file())

    def test_deltas_arrive_before_model_completion(self) -> None:
        seen = Event()
        release = Event()

        def block_model() -> None:
            seen.set()
            if not release.wait(5):
                raise TimeoutError("test did not release model")

        model = ChunkedModel(
            responses=[AIMessage(content="unused")],
            chunks=[[AIMessageChunk(content="首段"), AIMessageChunk(content="尾段")]],
            after_first_chunk=block_model,
        )
        self.bridge.session = self.make_session(model)
        self.request("turn.start", text="分块回答")
        try:
            self.assertTrue(seen.wait(5))
            # Read-state request must be rejected while the shared connection is in use.
            self.request("session.state")
            self.assertEqual(self.records()[-1]["error"]["code"], "busy")
        finally:
            release.set()
            self.join_turn()
        deltas = [
            item["data"]["text"] for item in self.records() if item.get("event") == "text.delta"
        ]
        self.assertEqual("".join(deltas), "首段尾段")

    def test_cancel_waits_for_tool_exit_and_releases_lock(self) -> None:
        entered, release = Event(), Event()

        @tool
        def blocked_tool() -> str:
            """Wait for the controlled test release."""
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test did not release tool")
            return "finished"

        model = FakeMessagesListChatModel(
            responses=[
                AIMessage(
                    content="", tool_calls=[{"id": "tool-1", "name": "blocked_tool", "args": {}}]
                ),
                AIMessage(content="done"),
            ]
        )
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        self.session.graph = build_graph(wrapper, [blocked_tool], checkpointer=InMemorySaver())
        self.request("turn.start", text="执行工具")
        try:
            self.assertTrue(entered.wait(5))
            run_id = self.records()[0]["result"]["run_id"]
            self.request("turn.cancel", run_id=run_id)
            self.request("turn.cancel", run_id=run_id)
            self.assertTrue(self.records()[-2]["ok"])
            self.assertTrue(self.lock_held.is_set())
            self.assertFalse(any(item.get("event") == "turn.finished" for item in self.records()))
        finally:
            release.set()
            self.join_turn()
        self.assertFalse(self.lock_held.is_set())
        self.assertEqual(self.records()[-1]["data"]["status"], "cancelled")
        self.assertEqual(
            len([item for item in self.records() if item.get("event") == "turn.finished"]), 1
        )

    def test_tool_result_and_saved_artifact_are_announced(self) -> None:
        self.model.responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "write-1",
                        "name": "write_file",
                        "args": {"path": "outputs/report.md", "content": "报告"},
                    }
                ],
            ),
            AIMessage(content="报告已保存"),
        ]
        self.request("turn.start", text="写报告")
        self.join_turn()
        records = self.records()
        self.assertEqual(
            [item["data"]["path"] for item in records if item.get("event") == "artifact"],
            ["outputs/report.md"],
        )
        self.assertEqual((self.root / "outputs/report.md").read_text(), "报告")
        for name in ["tool.started", "tool.finished"]:
            event = next(item for item in records if item.get("event") == name)
            self.assertEqual(event["data"]["tool_call_id"], "write-1")

    def test_new_session_and_resume_preserve_checkpoint(self) -> None:
        self.request("turn.start", text="原来的问题")
        self.join_turn()
        self.request("session.new")
        self.assertEqual(self.records()[-1]["result"]["messages"], [])
        new_id = self.session.thread_id
        self.request("session.resume", thread_id="missing")
        self.assertFalse(self.records()[-1]["ok"])
        self.assertEqual(self.session.thread_id, new_id)
        self.request("session.resume", thread_id="first")
        self.assertEqual(self.records()[-1]["result"]["messages"][0]["text"], "原来的问题")

    def test_file_and_trace_previews_enforce_boundaries(self) -> None:
        (self.root / "note.md").write_text("0123456789")
        self.request("file.read", path="note.md", offset=2, limit=3)
        self.assertEqual(self.records()[-1]["result"]["content"], "234")
        self.assertTrue(self.records()[-1]["result"]["truncated"])
        self.request("file.read", path="../outside.md")
        self.assertFalse(self.records()[-1]["ok"])
        self.session.trace_dir.mkdir()
        trace = self.session.trace_dir / "run.jsonl"
        trace.write_text('{"event":"end"}\n')
        self.request("trace.read", path=str(trace))
        self.assertEqual(self.records()[-1]["result"]["content"], trace.read_text())
        external = self.root / "other.jsonl"
        external.write_text("secret")
        (self.session.trace_dir / "link.jsonl").symlink_to(external)
        self.request("trace.read", path="link.jsonl")
        self.assertFalse(self.records()[-1]["ok"])
        self.assertNotIn("secret", self.output.getvalue())

    def test_protocol_validation_and_error_redaction(self) -> None:
        self.bridge.handle({"version": True, "request_id": "bad", "method": "session.state"})
        self.assertFalse(self.records()[-1]["ok"])
        self.request("sessions.list", limit=True)
        self.assertFalse(self.records()[-1]["ok"])
        self.session.list_sessions = Mock(side_effect=RuntimeError("password=secret"))
        self.request("sessions.list")
        self.assertNotIn("password", self.output.getvalue())
        self.assertIn("RuntimeError", self.records()[-1]["error"]["message"])

    def test_message_preview_bounds_large_text_and_tool_arguments(self) -> None:
        message = AIMessage(
            content="a" * 20000,
            tool_calls=[{"id": "write-1", "name": "write_file", "args": {"content": "b" * 20000}}],
        )
        result = message_view(message)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(str(result["text"])), 16000)
        self.assertLess(len(json.dumps(result)), 33000)

    def test_shutdown_and_malformed_input_are_protocol_only(self) -> None:
        source = StringIO('invalid\n{"version":1,"request_id":"exit","method":"shutdown"}\n')
        output = StringIO()
        self.assertEqual(serve(source, output), 0)
        records = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(records[0]["event"], "ready")
        self.assertEqual(records[1]["error"]["code"], "invalid_json")
        self.assertTrue(records[-1]["result"]["stopped"])

    def test_history_is_bounded(self) -> None:
        self.session.lock = lambda thread_id: nullcontext()
        # Each model turn needs a distinct message ID for add_messages to append it.
        self.model.responses = [AIMessage(content=f"answer {index}") for index in range(12)]
        for index in range(12):
            self.request("turn.start", text=f"question {index}")
            responses = [record for record in self.records() if record["type"] == "response"]
            self.assertTrue(responses[-1]["result"]["accepted"])
            self.join_turn()
            self.assertEqual(self.records()[-1]["data"]["status"], "completed")
        self.assertEqual(len(self.session.snapshot().values["messages"]), 25)
        self.request("session.state")
        result = self.records()[-1]["result"]
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["messages"]), 20)
        self.assertEqual(result["messages"][0]["text"], "question 2")
        self.assertEqual(result["messages"][-1]["text"], "answer 11")

    def test_resume_failure_after_validation_keeps_original_session(self) -> None:
        self.request("turn.start", text="original")
        self.join_turn()
        self.request("session.new")
        previous_id = self.session.thread_id
        with patch.object(self.bridge, "state", side_effect=RuntimeError("unavailable")):
            self.request("session.resume", thread_id="first")
        self.assertFalse(self.records()[-1]["ok"])
        self.assertEqual(self.session.thread_id, previous_id)

    def test_thread_identifiers_reject_whitespace_before_initialization(self) -> None:
        bridge = Bridge(self.output)
        self.addCleanup(bridge.close)
        bridge.handle(
            {
                "version": 1,
                "request_id": "init",
                "method": "initialize",
                "params": {"workspace": str(self.root), "thread_id": "bad id"},
            }
        )
        self.assertFalse(self.records()[-1]["ok"])
        self.assertEqual(self.records()[-1]["error"]["code"], "ProtocolError")
        self.request("session.resume", thread_id="bad id")
        self.assertFalse(self.records()[-1]["ok"])

    def test_cancel_before_worker_start_does_not_invoke_model(self) -> None:
        turn = ActiveTurn("run-1", "request-1")
        turn.cancel.set()
        self.bridge.execute(turn, "must not run")
        self.assertEqual(self.records()[-1]["data"]["status"], "cancelled")
        self.assertEqual(self.session.snapshot().values, {})
        self.assertFalse(self.session.trace_dir.exists())

    def test_close_waits_for_inflight_model_and_worker_cleanup(self) -> None:
        entered, release, closed = Event(), Event(), Event()

        def block_model() -> None:
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test did not release model")

        model = ChunkedModel(
            responses=[AIMessage(content="unused")],
            chunks=[[AIMessageChunk(content="partial"), AIMessageChunk(content="done")]],
            after_first_chunk=block_model,
        )
        self.bridge.session = self.make_session(model)
        self.request("turn.start", text="hold")

        def close_bridge() -> None:
            self.bridge.close()
            closed.set()

        closer = Thread(target=close_bridge)
        try:
            self.assertTrue(entered.wait(5))
            closer.start()
            self.assertFalse(closed.wait(0.05))
            self.assertTrue(self.lock_held.is_set())
        finally:
            release.set()
            if closer.ident is not None:
                closer.join(5)
            self.join_turn()
        self.assertTrue(closed.is_set())
        self.assertFalse(self.lock_held.is_set())
        self.assertIsNone(self.bridge.active)

    def test_new_session_failure_restores_previous_id(self) -> None:
        previous_id = self.session.thread_id
        with patch.object(self.bridge, "state", side_effect=RuntimeError("unavailable")):
            self.request("session.new")
        self.assertFalse(self.records()[-1]["ok"])
        self.assertEqual(self.session.thread_id, previous_id)

    def test_worker_start_failure_clears_active_and_can_close(self) -> None:
        with patch(
            "task_agent.bridge.Thread.start", side_effect=RuntimeError("thread unavailable")
        ):
            self.request("turn.start", text="question")
        self.assertFalse(self.records()[-1]["ok"])
        self.assertIsNone(self.bridge.active)
        self.bridge.close()

    def test_broken_finish_transport_cleans_up_without_uncaught_thread_error(self) -> None:
        class BrokenFinishOutput(StringIO):
            def write(self, text: str) -> int:
                if '"event": "turn.finished"' in text:
                    raise BrokenPipeError()
                return super().write(text)

        self.bridge.output = BrokenFinishOutput()
        with patch("threading.excepthook") as uncaught:
            self.request("turn.start", text="question")
            self.join_turn()
            self.bridge.close()
        self.assertTrue(self.bridge.transport_closed.is_set())
        self.assertFalse(self.lock_held.is_set())
        self.assertIsNone(self.bridge.active)
        uncaught.assert_not_called()

    def test_broken_acceptance_transport_never_leaves_unstarted_worker(self) -> None:
        class BrokenOutput(StringIO):
            def write(self, text: str) -> int:
                raise BrokenPipeError()

        self.bridge.output = BrokenOutput()
        self.request("turn.start", text="question")
        self.bridge.close()
        self.assertIsNone(self.bridge.active)
        self.assertTrue(self.bridge.transport_closed.is_set())
