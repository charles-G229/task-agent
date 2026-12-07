"""用真实图与内存 Saver 验证会话边界，模型和数据库连接使用受控替身。"""

import json
from collections.abc import Callable, Sequence
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, cast
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.base import CheckpointMetadata
from langgraph.checkpoint.memory import InMemorySaver

from task_agent.__main__ import main
from task_agent.graph import build_graph
from task_agent.persistence import PersistenceError, SessionInfo, session_title
from task_agent.session import ChatSession, SessionError, has_pending_turn
from task_agent.tools import build_tools
from task_agent.workspace import Workspace


class SessionTests(TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "workspace"
        self.root.mkdir()
        self.trace_dir = Path(self.directory.name) / "runs"
        self.saver = InMemorySaver()
        self.seen: list[list[BaseMessage]] = []

    def respond(self, messages: Sequence[BaseMessage]) -> AIMessage:
        self.seen.append(list(messages))
        return AIMessage(content="已完成")

    def model(self, respond: Callable[[Sequence[BaseMessage]], AIMessage]) -> Mock:
        model = Mock(spec=BaseChatModel)
        model.model_name = "controlled-session-model"
        model.bind_tools.return_value = RunnableLambda(respond)
        return model

    def list_sessions(self, root: Path, limit: int, offset: int) -> list[SessionInfo]:
        sessions: dict[str, SessionInfo] = {}
        for saved in self.saver.list(None, filter={"workspace_root": str(root.resolve())}):
            thread_id = saved.config["configurable"]["thread_id"]
            if thread_id not in sessions:
                timestamp = datetime.fromisoformat(saved.checkpoint["ts"])
                sessions[thread_id] = SessionInfo(
                    thread_id,
                    session_title(saved.checkpoint["channel_values"]),
                    timestamp,
                    timestamp,
                )
        ordered = sorted(sessions.values(), key=lambda item: item.updated_at, reverse=True)
        return ordered[offset : offset + limit]

    def session(
        self,
        *,
        thread_id: str = "session-one",
        root: Path | None = None,
        respond: Callable[[Sequence[BaseMessage]], AIMessage] | None = None,
        tools: Sequence[BaseTool] | None = None,
    ) -> ChatSession:
        workspace = Workspace(root or self.root)
        graph = build_graph(
            self.model(respond or self.respond),
            build_tools(workspace) if tools is None else tools,
            checkpointer=self.saver,
        )
        return ChatSession(
            graph=graph,
            workspace_root=workspace.root,
            trace_dir=self.trace_dir,
            recursion_limit=16,
            model_name="controlled-session-model",
            thread_id=thread_id,
            lock=lambda thread_id: nullcontext(),
            list_sessions=self.list_sessions,
        )

    def run_cli(
        self,
        inputs: Sequence[str],
        *,
        thread_id: str | None = "session-one",
        root: Path | None = None,
        continue_session: bool = False,
    ) -> tuple[int, str, str]:
        arguments = [
            "task-agent",
            "chat",
            "--workspace",
            str(root or self.root),
            "--trace-dir",
            str(self.trace_dir),
        ]
        if thread_id is not None:
            arguments.extend(["--thread-id", thread_id])
        if continue_session:
            arguments.append("--continue")
        connection = SimpleNamespace(
            saver=self.saver,
            lock=lambda thread_id: nullcontext(),
            list_sessions=self.list_sessions,
        )
        stdout, stderr = StringIO(), StringIO()
        with (
            patch("sys.argv", arguments),
            patch("builtins.input", side_effect=[*inputs, EOFError()]),
            patch("task_agent.session_factory.create_model", return_value=self.model(self.respond)),
            patch("task_agent.session_factory.open_postgres", return_value=nullcontext(connection)),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            code = main()
        return code, stdout.getvalue(), stderr.getvalue()

    def read_trace(self, path: Path) -> list[dict[str, Any]]:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_follow_up_keeps_history_and_one_system_message(self) -> None:
        session = self.session()
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            session.turn("产品 A 的销量是多少？")
            trace = session.turn("它的数据来自哪个文件？")
        self.assertEqual(
            [message.type for message in self.seen[1]], ["system", "human", "ai", "human"]
        )
        self.assertEqual(str(self.seen[1][1].content), "产品 A 的销量是多少？")
        state = session.graph.get_state({"configurable": {"thread_id": session.thread_id}})
        self.assertEqual(len(state.values["messages"]), 5)
        self.assertEqual(state.values["workspace_root"], str(self.root.resolve()))
        self.assertEqual((state.metadata or {}).get("workspace_root"), str(self.root.resolve()))
        records = self.read_trace(trace)
        self.assertEqual(records[0]["thread_id"], session.thread_id)
        self.assertFalse(records[0]["resuming"])
        self.assertEqual(
            [message["type"] for message in records[0]["messages"]],
            ["system", "human", "ai", "human"],
        )
        self.assertEqual(records[0]["workspace_root"], str(self.root.resolve()))
        self.assertEqual(records[-1]["status"], "completed")

    def test_recompiled_graph_continues_existing_thread_and_isolates_new_thread(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.session().turn("记住输入文件 sales.csv")
            self.session().turn("刚才的文件叫什么？")
            self.session(thread_id="session-two").turn("独立任务")
        self.assertEqual(
            [message.type for message in self.seen[1]], ["system", "human", "ai", "human"]
        )
        self.assertEqual([message.type for message in self.seen[2]], ["system", "human"])
        self.assertNotIn("sales.csv", str(self.seen[2]))

    def test_reusing_thread_with_another_workspace_is_rejected_before_model_call(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.session().turn("第一项任务")
        another = Path(self.directory.name) / "another"
        another.mkdir()
        with self.assertRaises(SessionError):
            self.session(root=another).turn("读取另一目录")
        self.assertEqual(len(self.seen), 1)
        state = self.session().graph.get_state({"configurable": {"thread_id": "session-one"}})
        self.assertEqual(state.values["workspace_root"], str(self.root.resolve()))
        self.assertEqual(len(state.values["messages"]), 3)

    def test_existing_checkpoint_without_workspace_binding_is_rejected(self) -> None:
        session = self.session()
        session.graph.update_state(
            {"configurable": {"thread_id": session.thread_id}},
            {"messages": [HumanMessage(content="旧格式历史")]},
        )
        with self.assertRaises(SessionError):
            session.validate()
        with self.assertRaises(SessionError):
            session.turn("不能自动绑定另一个目录")
        self.assertEqual(self.seen, [])

    def test_checkpoint_before_start_uses_metadata_workspace_binding(self) -> None:
        session = self.session()
        empty = session.graph.get_state(session.config())
        snapshot = empty._replace(
            values={},
            created_at="2026-12-03T00:00:00+00:00",
            next=("__start__",),
            metadata=cast(CheckpointMetadata, {"workspace_root": str(self.root.resolve())}),
        )
        with (
            patch.object(session.graph, "get_state", return_value=snapshot),
            patch(
                "task_agent.session.run_graph", return_value=self.trace_dir / "retry.jsonl"
            ) as run,
        ):
            self.assertEqual(session.snapshot(), snapshot)
            with self.assertRaises(SessionError):
                session.turn("新输入应等待旧轮次恢复")
            session.retry()
        run.assert_called_once_with(
            session.graph,
            None,
            self.trace_dir,
            16,
            "controlled-session-model",
            thread_id=session.thread_id,
        )
        mismatched = snapshot._replace(
            metadata=cast(CheckpointMetadata, {"workspace_root": str(self.root / "another")})
        )
        with patch.object(session.graph, "get_state", return_value=mismatched):
            with self.assertRaises(SessionError):
                session.snapshot()

    def test_pending_detection_checks_messages_when_next_is_empty(self) -> None:
        session = self.session()
        empty = session.graph.get_state(session.config())
        cases: list[tuple[list[BaseMessage], bool]] = [
            ([], False),
            ([HumanMessage(content="等待模型响应")], True),
            ([ToolMessage(content="工具结果", tool_call_id="saved-call")], True),
            (
                [
                    AIMessage(
                        content="",
                        tool_calls=[{"name": "list_files", "args": {}, "id": "saved-call"}],
                    )
                ],
                True,
            ),
            ([AIMessage(content="本轮完成")], False),
        ]
        for messages, pending in cases:
            with self.subTest(messages=messages):
                snapshot = empty._replace(
                    values={"messages": messages, "workspace_root": str(self.root.resolve())},
                    next=(),
                )
                self.assertEqual(has_pending_turn(snapshot), pending)
                if pending:
                    with (
                        patch.object(session.graph, "get_state", return_value=snapshot),
                        patch("task_agent.session.run_graph") as run,
                    ):
                        with self.assertRaises(SessionError):
                            session.turn("不允许插入新轮次")
                        run.assert_not_called()
                        session.retry()
                        self.assertIsNone(run.call_args.args[1])
        terminal_with_next = empty._replace(
            values={"messages": [AIMessage(content="已有回答")]}, next=("model",)
        )
        self.assertTrue(has_pending_turn(terminal_with_next))

    def test_failed_model_turn_blocks_new_input_and_retry_reuses_saved_tool_result(self) -> None:
        executions: list[str] = []
        failed = False

        @tool
        def sample() -> str:
            """读取受控测试数据。"""
            executions.append("sample")
            return "样本结果"

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            nonlocal failed
            self.seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                if not failed:
                    failed = True
                    raise TimeoutError("模拟工具完成后的模型超时")
                return AIMessage(content="已读取样本结果")
            return AIMessage(
                content="",
                tool_calls=[{"name": "sample", "args": {}, "id": "read-sample"}],
            )

        session = self.session(respond=respond, tools=[sample])
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            with self.assertRaises(TimeoutError):
                session.turn("读取样本")
            resumed = self.session(respond=respond, tools=[sample])
            with self.assertRaises(SessionError):
                resumed.turn("这条输入应被拒绝")
            trace = resumed.retry()
        self.assertEqual(executions, ["sample"])
        self.assertEqual(
            [message.type for message in self.seen[-1]], ["system", "human", "ai", "tool"]
        )
        tool_message = self.seen[-1][-1]
        assert isinstance(tool_message, ToolMessage)
        self.assertEqual(tool_message.tool_call_id, "read-sample")
        self.assertNotIn("这条输入应被拒绝", str(self.seen))
        records = self.read_trace(trace)
        self.assertEqual(records[0]["thread_id"], "session-one")
        self.assertTrue(records[0]["resuming"])
        self.assertEqual(
            [message["type"] for message in records[0]["messages"]],
            ["system", "human", "ai", "tool"],
        )
        self.assertEqual(records[0]["messages"][-1]["data"]["tool_call_id"], "read-sample")
        self.assertEqual(records[-1]["status"], "completed")
        self.assertEqual(
            [record["node"] for record in records if record["event"] == "node"], ["model"]
        )

    def test_failed_tool_turn_retry_preserves_tool_call_linkage(self) -> None:
        attempts = 0

        @tool("read_file")
        def flaky() -> str:
            """首次执行模拟内部错误，再次执行返回结果。"""
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("模拟工具内部异常")
            return "恢复结果"

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            self.seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="工具已恢复")
            return AIMessage(
                content="",
                tool_calls=[{"name": "read_file", "args": {}, "id": "flaky-call"}],
            )

        session = self.session(respond=respond, tools=[flaky])
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            with self.assertRaises(RuntimeError):
                session.turn("执行工具")
            with self.assertRaises(SessionError):
                session.turn("新输入")
            session.retry()
        self.assertEqual(attempts, 2)
        self.assertEqual(
            [message.type for message in self.seen[-1]], ["system", "human", "ai", "tool"]
        )
        response = self.seen[-1][-1]
        assert isinstance(response, ToolMessage)
        self.assertEqual(response.tool_call_id, "flaky-call")
        self.assertEqual(response.content, "恢复结果")

    def test_unknown_failed_tool_is_not_replayed(self) -> None:
        attempts = 0

        @tool
        def flaky() -> str:
            """首次执行模拟内部错误，再次执行返回结果。"""
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("模拟工具内部异常")
            return "恢复结果"

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            self.seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="工具已恢复")
            return AIMessage(
                content="",
                tool_calls=[{"name": "flaky", "args": {}, "id": "flaky-call"}],
            )

        session = self.session(respond=respond, tools=[flaky])
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            with self.assertRaises(RuntimeError):
                session.turn("执行工具")
            with self.assertRaises(SessionError):
                session.turn("新输入")
            with self.assertRaisesRegex(SessionError, "拒绝自动重放"):
                session.retry()
        self.assertEqual(attempts, 1)
        self.assertEqual(session.snapshot().next, ("tools",))

    def test_cli_commands_and_new_thread_do_not_become_model_messages(self) -> None:
        code, _, stderr = self.run_cli(
            [
                "",
                "/help",
                "/state",
                "/history",
                "第一轮",
                "/state",
                "/history",
                "/new",
                "新会话",
                "/exit",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(len(self.seen), 2)
        self.assertEqual([message.type for message in self.seen[1]], ["system", "human"])
        self.assertEqual(str(self.seen[1][-1].content), "新会话")
        traces = [self.read_trace(path) for path in self.trace_dir.glob("*.jsonl")]
        self.assertEqual(len(traces), 2)
        self.assertEqual(len({trace[0]["thread_id"] for trace in traces}), 2)

    def test_cli_eof_then_reopen_same_thread_restores_history(self) -> None:
        code, _, stderr = self.run_cli(["第一次输入"])
        self.assertEqual(code, 0, stderr)
        code, _, stderr = self.run_cli(["接着讨论", "/exit"])
        self.assertEqual(code, 0, stderr)
        self.assertEqual(
            [message.type for message in self.seen[1]], ["system", "human", "ai", "human"]
        )
        self.assertEqual(str(self.seen[1][1].content), "第一次输入")

    def test_empty_chat_eof_creates_no_turn(self) -> None:
        code, _, stderr = self.run_cli([], thread_id=None)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(self.seen, [])
        self.assertEqual(list(self.trace_dir.glob("*.jsonl")), [])

    def test_retry_of_completed_turn_is_rejected(self) -> None:
        session = self.session()
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            session.turn("普通任务")
        with self.assertRaises(SessionError):
            session.retry()
        self.assertEqual(len(self.seen), 1)

    def test_sessions_picker_restores_messages_and_commands_stay_local(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.session().turn("记住 sales.csv")
        code, output, stderr = self.run_cli(
            ["/sessions", "1", "刚才的文件是什么？", "/exit"],
            thread_id=None,
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("已恢复会话 记住 sales.csv", output)
        self.assertIn("助手  已完成", output)
        self.assertEqual([item.type for item in self.seen[-1]], ["system", "human", "ai", "human"])
        self.assertEqual(self.seen[-1][1].content, "记住 sales.csv")

    def test_continue_uses_latest_session_in_current_workspace(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.session().turn("较早的会话")
            self.session(thread_id="session-two").turn("最近的会话")
            another = self.root.parent / "another"
            another.mkdir()
            self.session(thread_id="other-workspace", root=another).turn("其他目录")
        code, output, stderr = self.run_cli(
            ["继续", "/exit"],
            thread_id=None,
            continue_session=True,
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("已恢复会话 最近的会话", output)
        self.assertEqual(self.seen[-1][1].content, "最近的会话")

    def test_continue_without_history_reports_actionable_error(self) -> None:
        code, _, stderr = self.run_cli([], thread_id=None, continue_session=True)
        self.assertEqual(code, 1)
        self.assertIn("去掉 --continue", stderr)
        self.assertEqual(self.seen, [])

    def test_continue_and_explicit_thread_are_mutually_exclusive(self) -> None:
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as raised:
            self.run_cli([], continue_session=True)
        self.assertEqual(raised.exception.code, 2)

    def test_picker_cancel_invalid_selection_and_eof(self) -> None:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.session().turn("保存的会话")
        code, output, stderr = self.run_cli(
            ["/sessions", "abc", "999", "p", "n", "", "独立问题", "/exit"],
            thread_id=None,
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("有效编号", output)
        self.assertEqual([item.type for item in self.seen[-1]], ["system", "human"])
        code, _, stderr = self.run_cli(["/sessions"], thread_id=None)
        self.assertEqual(code, 0, stderr)

    def test_picker_paginates_without_changing_current_session_on_cancel(self) -> None:
        session = self.session()
        timestamp = datetime.fromisoformat("2026-12-03T12:00:00+00:00")
        rows = [SessionInfo(str(i), f"会话 {i}", timestamp, timestamp) for i in range(25)]
        listing = Mock(side_effect=lambda root, limit, offset: rows[offset : offset + limit])
        session.list_sessions = listing
        with patch("builtins.input", side_effect=["n", "p", ""]), redirect_stdout(StringIO()):
            session.choose_session()
        self.assertEqual([call.args[2] for call in listing.call_args_list], [0, 20, 0])
        self.assertEqual(session.thread_id, "session-one")

    def test_failed_resume_preserves_current_session(self) -> None:
        session = self.session()
        with self.assertRaises(SessionError):
            session.resume("missing")
        self.assertEqual(session.thread_id, "session-one")
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            another = self.root.parent / "another"
            another.mkdir()
            self.session(thread_id="other-workspace", root=another).turn("其他目录")
        with self.assertRaises(SessionError):
            session.resume("other-workspace")
        self.assertEqual(session.thread_id, "session-one")
        session.lock = Mock(side_effect=PersistenceError("会话占用"))
        with self.assertRaises(PersistenceError):
            session.resume("busy")
        self.assertEqual(session.thread_id, "session-one")

    def test_session_title_handles_pending_start_and_limits_length(self) -> None:
        self.assertEqual(
            session_title({"__start__": {"messages": [HumanMessage(content="第一行\n第二行")]}}),
            "第一行 第二行",
        )
        self.assertEqual(len(session_title({"messages": [HumanMessage(content="长" * 100)]})), 60)
        self.assertEqual(session_title({}), "未完成的会话")
