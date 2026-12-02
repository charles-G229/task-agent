from collections.abc import Sequence
from unittest import TestCase
from unittest.mock import Mock

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langgraph.errors import GraphRecursionError

from enterprise_agent.baseline import windows
from enterprise_agent.data import Fixture
from enterprise_agent.graph import build_graph, initial_state
from enterprise_agent.tools import build_tools


class GraphTests(TestCase):
    def setUp(self) -> None:
        self.source = Fixture()
        self.period = windows(self.source.as_of)[1]

    def test_tool_round_trip_and_reducer(self) -> None:
        seen: list[list[BaseMessage]] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            seen.append(list(messages))
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="已获得工具结果")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "summarize_services",
                        "args": dict(self.period),
                        "id": "summary-1",
                    }
                ],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.source))
        self.assertEqual(set(graph.get_graph().nodes), {"__start__", "model", "tools", "__end__"})
        result = graph.invoke(initial_state("检查最近半小时", self.source.as_of))
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(result["messages"]), 5)
        self.assertEqual([item.type for item in seen[1]], ["system", "human", "ai", "tool"])
        tool_result = result["messages"][3]
        self.assertIsInstance(tool_result, ToolMessage)
        assert isinstance(tool_result, ToolMessage)
        self.assertEqual(tool_result.tool_call_id, "summary-1")
        self.assertIn('"requests": 2', str(tool_result.content))

    def test_validation_error_returns_to_model(self) -> None:
        observed: list[ToolMessage] = []

        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            latest = messages[-1]
            if isinstance(latest, ToolMessage):
                observed.append(latest)
                return AIMessage(content="参数错误，停止此次查询")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "summarize_services",
                        "args": {"start_ms": "bad"},
                        "id": "bad-1",
                    }
                ],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.source))
        graph.invoke(initial_state("检查最近半小时", self.source.as_of))
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0].status, "error")
        self.assertEqual(observed[0].tool_call_id, "bad-1")

    def test_repeated_calls_hit_graph_limit(self) -> None:
        def respond(messages: Sequence[BaseMessage]) -> AIMessage:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "summarize_services",
                        "args": dict(self.period),
                        "id": f"repeat-{len(messages)}",
                    }
                ],
            )

        model = Mock(spec=BaseChatModel)
        model.bind_tools.return_value = RunnableLambda(respond)
        graph = build_graph(model, build_tools(self.source))
        with self.assertRaises(GraphRecursionError):
            graph.invoke(initial_state("检查最近半小时", self.source.as_of), {"recursion_limit": 3})
