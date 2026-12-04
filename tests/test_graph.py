import json
from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langgraph.errors import GraphRecursionError
from pydantic import ValidationError

from task_agent.__main__ import main
from task_agent.graph import build_graph, initial_state
from task_agent.tools import build_tools
from task_agent.workspace import Workspace


class GraphTests(TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "task"
        self.root.mkdir()
        (self.root / "inputs").mkdir()
        (self.root / "inputs/data.csv").write_text("name,value\na,3\nb,5\n", encoding="utf-8")
        (self.root / "inputs/notes.md").write_text("value 单位为个。", encoding="utf-8")
        self.workspace = Workspace(self.root)

    def test_tool_round_trip_and_reducer(self) -> None:
        seen: list[list[BaseMessage]] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="已读取文件")
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "read_file", "args": {"path": "inputs/data.csv"}, "id": "read-1"}
                ],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.workspace))
        self.assertEqual(
            set(graph.get_graph().nodes),
            {"__start__", "model", "approval_gate", "tools", "__end__"},
        )
        result = graph.invoke(initial_state("读取 CSV", self.workspace.root))
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(result["messages"]), 5)
        self.assertEqual([item.type for item in seen[1]], ["system", "human", "ai", "tool"])
        tool_result = result["messages"][3]
        assert isinstance(tool_result, ToolMessage)
        self.assertEqual(tool_result.tool_call_id, "read-1")
        self.assertEqual(json.loads(str(tool_result.content))["content"], "name,value\na,3\nb,5\n")

    def test_validation_error_returns_to_model(self) -> None:
        observed: list[ToolMessage] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            latest = messages[-1]
            if isinstance(latest, ToolMessage):
                observed.append(latest)
                return AIMessage(content="参数错误，停止此次读取")
            return AIMessage(
                content="",
                tool_calls=[{"name": "read_file", "args": {"path": 123}, "id": "bad-1"}],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.workspace))
        graph.invoke(initial_state("读取文件", self.workspace.root))
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0].status, "error")
        self.assertEqual(observed[0].tool_call_id, "bad-1")

    def test_repeated_calls_hit_graph_limit(self) -> None:
        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            return AIMessage(
                content="",
                tool_calls=[{"name": "list_files", "args": {}, "id": f"repeat-{len(messages)}"}],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.workspace))
        with self.assertRaises(GraphRecursionError):
            graph.invoke(initial_state("读取文件", self.workspace.root), {"recursion_limit": 3})

    def test_path_error_can_be_corrected_via_tool_message(self) -> None:
        outside = Path(self.directory.name) / "outside.txt"
        outside.write_text("outside-marker", encoding="utf-8")
        observed: list[ToolMessage] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            latest = messages[-1]
            if isinstance(latest, ToolMessage):
                observed.append(latest)
                if latest.status == "error":
                    return AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "read_file",
                                "args": {"path": "inputs/notes.md"},
                                "id": "fixed",
                            }
                        ],
                    )
                return AIMessage(content="已改用 Workspace 内文件")
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "read_file", "args": {"path": "../outside.txt"}, "id": "outside"}
                ],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.workspace))
        result = graph.invoke(initial_state("读取说明", self.workspace.root))
        self.assertEqual([item.status for item in observed], ["error", "success"])
        self.assertEqual([item.tool_call_id for item in observed], ["outside", "fixed"])
        self.assertNotIn("outside-marker", str(result["messages"]))

    def test_tool_schemas_reject_invalid_parameters(self) -> None:
        tools = {tool.name: tool for tool in build_tools(self.workspace)}
        self.assertEqual(set(tools), {"list_files", "read_file", "search_files", "write_file"})
        cases: list[tuple[str, dict[str, object]]] = [
            ("list_files", {"limit": True}),
            ("list_files", {"limit": 101}),
            ("list_files", {"unknown": "value"}),
            ("read_file", {"path": "inputs/data.csv", "offset": "0"}),
            ("read_file", {"path": "inputs/data.csv", "max_chars": 16001}),
            ("read_file", {"path": ""}),
            ("search_files", {"query": ""}),
            ("search_files", {"query": "value", "limit": 21}),
            ("search_files", {"query": "a" * 201}),
            ("write_file", {"path": "outputs/report.md", "content": "报告", "overwrite": "true"}),
        ]
        for name, arguments in cases:
            with self.subTest(name=name, arguments=arguments), self.assertRaises(ValidationError):
                tools[name].invoke(arguments)

    def test_cli_creates_report_through_all_four_tools(self) -> None:
        report = "# 数据说明\n\n来源 inputs/data.csv 和 inputs/notes.md。a 为 3 个，b 为 5 个。\n"
        seen: list[list[BaseMessage]] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            seen.append(list(messages))
            results = [message for message in messages if isinstance(message, ToolMessage)]
            self.assertTrue(all(message.status == "success" for message in results))
            if not results:
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "list_files", "args": {"path": "inputs"}, "id": "list"}],
                )
            if len(results) == 1:
                self.assertIn("inputs/data.csv", str(results[-1].content))
                return AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "search_files", "args": {"query": "单位"}, "id": "search"}
                    ],
                )
            if len(results) == 2:
                self.assertIn("inputs/notes.md", str(results[-1].content))
                return AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "read_file", "args": {"path": "inputs/data.csv"}, "id": "csv"},
                        {"name": "read_file", "args": {"path": "inputs/notes.md"}, "id": "notes"},
                    ],
                )
            if len(results) == 4:
                self.assertIn("a,3", str(results[-2].content))
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "write_file",
                            "args": {"path": "outputs/report.md", "content": report},
                            "id": "write",
                        }
                    ],
                )
            self.assertEqual(json.loads(str(results[-1].content))["path"], "outputs/report.md")
            return AIMessage(content="已保存 outputs/report.md")

        model = Mock(spec=BaseChatModel)
        model.model_name = "controlled-test-model"
        model.bind_tools.return_value = RunnableLambda(respond)
        logs = Path(self.directory.name) / "runs"
        arguments = [
            "task-agent",
            "run",
            "--workspace",
            str(self.root),
            "--trace-dir",
            str(logs),
        ]
        stdout, stderr = StringIO(), StringIO()
        with (
            patch("sys.argv", arguments),
            patch("task_agent.__main__.create_model", return_value=model),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            self.assertEqual(main(), 0, stderr.getvalue())
        self.assertEqual(len(seen), 5)
        self.assertEqual((self.root / "outputs/report.md").read_text(encoding="utf-8"), report)
        self.assertIn("outputs/report.md", stdout.getvalue())
        traces = list(logs.glob("*.jsonl"))
        self.assertEqual(len(traces), 1)
        records = [json.loads(line) for line in traces[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual(records[-1]["status"], "completed")
        self.assertIn(str(self.root), records[0]["messages"][0]["data"]["content"])

    def test_invalid_workspace_fails_before_model_initialization(self) -> None:
        arguments = ["task-agent", "run", "--workspace", str(self.root / "missing")]
        with (
            patch("sys.argv", arguments),
            patch("task_agent.__main__.create_model") as create_model,
            redirect_stderr(StringIO()),
        ):
            self.assertEqual(main(), 1)
        create_model.assert_not_called()
