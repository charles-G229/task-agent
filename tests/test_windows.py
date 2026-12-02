import json
from collections.abc import Sequence
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from enterprise_agent.baseline import windows
from enterprise_agent.data import Fixture, describe_window, timestamp
from enterprise_agent.graph import build_graph, initial_state
from enterprise_agent.tools import ToolInputError, build_tools


class WindowRegressionTests(TestCase):
    def test_program_calculates_prompt_windows_across_midnight(self) -> None:
        as_of = timestamp("2026-11-25T00:15:00+08:00")
        previous, recent = windows(as_of)
        instruction = str(initial_state("比较最近半小时与前半小时", as_of)["messages"][0].content)
        self.assertIn(
            json.dumps({"前半小时": previous, "最近半小时": recent}, ensure_ascii=False),
            instruction,
        )
        self.assertEqual(describe_window(**previous)["start_iso"], "2026-11-24T23:15:00+08:00")
        self.assertEqual(describe_window(**recent)["end_iso"], "2026-11-25T00:15:00+08:00")
        self.assertEqual(as_of, timestamp("2026-11-24T16:15:00+00:00"))

    def test_future_windows_are_rejected_before_query(self) -> None:
        source = Fixture()
        tools = build_tools(source, all_tools=True, as_of=source.as_of)
        for tool in tools:
            arguments: dict[str, object] = {
                "start_ms": source.as_of,
                "end_ms": source.as_of + 1_800_000,
            }
            if tool.name != "summarize_services":
                arguments["service"] = "checkout"
            if tool.name == "error_events":
                arguments["limit"] = 1
            with self.subTest(tool=tool.name), patch.object(source, tool.name) as query:
                with self.assertRaisesRegex(ToolInputError, "超过本次参考时间"):
                    tool.invoke(arguments)
                query.assert_not_called()

    def test_recorded_bad_window_can_be_corrected_through_tool_feedback(self) -> None:
        source = Fixture()
        previous, recent = windows(source.as_of)
        observed: list[ToolMessage] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            responses = [item for item in messages if isinstance(item, ToolMessage)]
            if not responses:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "summarize_services",
                            "id": "bad-window",
                            "args": {"start_ms": 1795572000000, "end_ms": 1795573800000},
                        }
                    ],
                )
            if responses[-1].status == "error":
                return AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "summarize_services", "id": "previous", "args": dict(previous)},
                        {"name": "summarize_services", "id": "recent", "args": dict(recent)},
                    ],
                )
            observed.extend(responses)
            return AIMessage(content="已收到两个修正窗口的证据")

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(source, as_of=source.as_of))
        with patch.object(source, "summarize_services", wraps=source.summarize_services) as query:
            graph.invoke(initial_state("比较最近半小时与前半小时", source.as_of))
            self.assertEqual(query.call_count, 2)
            for call in query.call_args_list:
                self.assertLessEqual(call.args[1], source.as_of)
        self.assertEqual(observed[0].status, "error")
        self.assertIn("超过本次参考时间", str(observed[0].content))
        before = json.loads(str(observed[1].content))
        after = json.loads(str(observed[2].content))
        self.assertEqual(before["window"], describe_window(**previous))
        self.assertEqual(after["window"], describe_window(**recent))
        self.assertEqual(before["items"][0]["requests"], 4)
        self.assertEqual(after["items"][0]["requests"], 2)
        self.assertEqual(before["items"][0]["error_percent"], 25.0)
        self.assertEqual(after["items"][0]["error_percent"], 50.0)
        self.assertIsNone(after["items"][1]["error_percent"])
