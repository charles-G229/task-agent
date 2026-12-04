"""通过 CLI、真实 Graph 和 runner 验证异常边界，模型使用受控替身。"""

import json
from collections.abc import Callable, Sequence
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool, tool

from task_agent.__main__ import main


@tool
def read_sample(fail: bool = False) -> str:
    """读取测试数据，可通过参数模拟查询超时。"""
    if fail:
        raise TimeoutError("测试查询超时")
    return "测试数据"


class FailurePathTests(TestCase):
    def run_cli(
        self,
        respond: Callable[[Sequence[BaseMessage]], BaseMessage],
        *,
        tools: Sequence[BaseTool] = (read_sample,),
        recursion_limit: int = 16,
    ) -> tuple[int, str, str, list[dict[str, Any]]]:
        model = Mock(spec=BaseChatModel)
        model.model_name = "controlled-test-model"
        model.bind_tools.return_value = RunnableLambda(respond)
        stdout, stderr = StringIO(), StringIO()
        with TemporaryDirectory() as directory:
            arguments = [
                "task-agent",
                "run",
                "测试异常处理",
                "--workspace",
                directory,
                "--trace-dir",
                directory,
                "--recursion-limit",
                str(recursion_limit),
            ]
            with (
                patch("sys.argv", arguments),
                patch("task_agent.__main__.create_model", return_value=model),
                patch("task_agent.__main__.build_tools", return_value=list(tools)),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                exit_code = main()
            paths = list(Path(directory).glob("*.jsonl"))
            self.assertEqual(len(paths), 1)
            records = [
                json.loads(line) for line in paths[0].read_text(encoding="utf-8").splitlines()
            ]
        self.assertEqual(records[0]["event"], "start")
        self.assertEqual(records[-1]["event"], "end")
        self.assertEqual(sum(record["event"] == "end" for record in records), 1)
        return exit_code, stdout.getvalue(), stderr.getvalue(), records

    def test_success_records_completed_and_returns_zero(self) -> None:
        code, stdout, _, records = self.run_cli(lambda messages: AIMessage(content="完成"))
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "完成\n")
        self.assertEqual(
            [record["event"] for record in records], ["start", "node.enter", "node", "end"]
        )
        self.assertEqual(records[-1]["status"], "completed")

    def test_mixed_tool_success_and_timeout_return_to_model(self) -> None:
        seen: list[list[BaseMessage]] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="部分查询超时，证据不足")
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "read_sample", "args": {"fail": False}, "id": "good"},
                    {"name": "read_sample", "args": {"fail": True}, "id": "timeout"},
                ],
            )

        code, stdout, _, records = self.run_cli(respond)
        self.assertEqual(code, 0)
        self.assertIn("证据不足", stdout)
        self.assertEqual(len(seen), 2)
        results = [message for message in seen[1] if isinstance(message, ToolMessage)]
        self.assertEqual([message.tool_call_id for message in results], ["good", "timeout"])
        self.assertEqual([message.status for message in results], ["success", "error"])
        self.assertEqual(results[0].content, "测试数据")
        self.assertIn("测试查询超时", str(results[1].content))
        self.assertEqual(
            [record["node"] for record in records if record["event"] == "node"],
            ["model", "tools", "model"],
        )
        logged = next(
            record for record in records if record["event"] == "node" and record["node"] == "tools"
        )["messages"]
        self.assertEqual([message["data"]["status"] for message in logged], ["success", "error"])
        self.assertEqual(records[-1]["status"], "completed")

    def test_unhandled_tool_error_ends_run(self) -> None:
        @tool
        def broken_tool() -> str:
            """模拟工具内部程序错误。"""
            raise RuntimeError("内部错误详情")

        calls: list[list[BaseMessage]] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            calls.append(list(messages))
            return AIMessage(
                content="",
                tool_calls=[{"name": "broken_tool", "args": {}, "id": "broken"}],
            )

        code, stdout, stderr, records = self.run_cli(respond, tools=[broken_tool])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(len(calls), 1)
        self.assertIn("运行失败（RuntimeError）", stderr)
        self.assertNotIn("内部错误详情", stderr)
        self.assertEqual(
            [record["node"] for record in records if record["event"] == "node"], ["model"]
        )
        self.assertEqual(records[-1]["status"], "error")
        self.assertEqual(records[-1]["error_type"], "RuntimeError")

    def test_invalid_model_responses_preserve_message_and_reason(self) -> None:
        cases = [
            (AIMessage(content="  "), "模型返回了空答案"),
            (
                AIMessage(
                    content="",
                    invalid_tool_calls=[
                        {
                            "name": "read_sample",
                            "args": "{broken",
                            "id": "invalid",
                            "error": "invalid JSON",
                        }
                    ],
                ),
                "无法解析的工具调用",
            ),
            (
                AIMessage(content="部分答案", response_metadata={"finish_reason": "length"}),
                "length",
            ),
            (
                AIMessage(content="", response_metadata={"finish_reason": "content_filter"}),
                "content_filter",
            ),
        ]
        for response, reason in cases:
            with self.subTest(reason=reason):
                code, stdout, stderr, records = self.run_cli(Mock(return_value=response))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("ModelResponseError", stderr)
                self.assertIn(reason, stderr)
                self.assertEqual(
                    [record["event"] for record in records], ["start", "node.enter", "end"]
                )
                end = records[-1]
                self.assertEqual(end["status"], "invalid_model_response")
                self.assertIn(reason, end["reason"])
                self.assertEqual(end["message"]["type"], "ai")
                data = end["message"]["data"]
                self.assertEqual(data["content"], response.content)
                self.assertEqual(data["invalid_tool_calls"], response.invalid_tool_calls)
                self.assertEqual(data["response_metadata"], response.response_metadata)

    def test_unexpected_message_type_ends_run(self) -> None:
        code, stdout, stderr, records = self.run_cli(
            lambda messages: HumanMessage(content="错误角色")
        )
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("模型没有返回 AIMessage", stderr)
        self.assertEqual(records[-1]["status"], "error")
        self.assertEqual(records[-1]["error_type"], "ValueError")

    def test_model_call_failure_ends_run(self) -> None:
        for error in (TimeoutError("请求超时详情"), RuntimeError("模型客户端错误详情")):
            with self.subTest(error=type(error).__name__):
                code, stdout, stderr, records = self.run_cli(Mock(side_effect=error))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn(f"运行失败（{type(error).__name__}）", stderr)
                self.assertNotIn(str(error), stderr)
                self.assertEqual(
                    [record["event"] for record in records], ["start", "node.enter", "end"]
                )
                self.assertEqual(records[-1]["status"], "error")
                self.assertEqual(records[-1]["error_type"], type(error).__name__)

    def test_failure_after_tool_preserves_completed_node_records(self) -> None:
        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            if isinstance(messages[-1], ToolMessage):
                raise TimeoutError("第二次模型请求超时")
            return AIMessage(
                content="",
                tool_calls=[{"name": "read_sample", "args": {}, "id": "before-failure"}],
            )

        code, stdout, _, records = self.run_cli(respond)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(
            [record["node"] for record in records if record["event"] == "node"], ["model", "tools"]
        )
        result = next(
            record for record in records if record["event"] == "node" and record["node"] == "tools"
        )["messages"][0]["data"]
        self.assertEqual(result["tool_call_id"], "before-failure")
        self.assertEqual(result["content"], "测试数据")
        self.assertEqual(records[-1]["status"], "error")
        self.assertEqual(records[-1]["error_type"], "TimeoutError")

    def test_recursion_limit_records_reason_and_returns_two(self) -> None:
        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            return AIMessage(
                content="",
                tool_calls=[{"name": "read_sample", "args": {}, "id": f"call-{len(messages)}"}],
            )

        code, stdout, stderr, records = self.run_cli(respond, recursion_limit=3)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("已达到图执行步数上限", stderr)
        self.assertEqual(
            [record["node"] for record in records if record["event"] == "node"],
            ["model", "tools", "model"],
        )
        self.assertEqual(records[-1]["status"], "recursion_limit")

    def test_keyboard_interrupt_records_cancelled_and_returns_130(self) -> None:
        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            raise KeyboardInterrupt

        code, stdout, stderr, records = self.run_cli(respond)
        self.assertEqual(code, 130)
        self.assertEqual(stdout, "")
        self.assertIn("用户中断运行", stderr)
        self.assertEqual([record["event"] for record in records], ["start", "node.enter", "end"])
        self.assertEqual(records[-1]["status"], "cancelled")
