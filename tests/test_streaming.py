"""验证真实 Graph 在模型调用结束前刷新文本，并保留完整节点记录。"""

import json
from collections.abc import Callable, Iterator
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest import TestCase
from unittest.mock import Mock

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from task_agent.graph import ModelResponseError, build_graph, initial_state
from task_agent.runner import run_graph


class ChunkedModel(FakeMessagesListChatModel):
    chunks: list[list[AIMessageChunk]]
    after_first_chunk: Callable[[], None] | None = None

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        response = self.chunks[self.i]
        self.i += 1
        for index, chunk in enumerate(response):
            yield ChatGenerationChunk(message=chunk)
            if index == 0 and self.after_first_chunk is not None:
                self.after_first_chunk()


class ObservedOutput(StringIO):
    def __init__(self, expected: str, flushed: Event) -> None:
        super().__init__()
        self.expected = expected
        self.flushed = flushed

    def flush(self) -> None:
        super().flush()
        if self.getvalue() == self.expected:
            self.flushed.set()


class StreamingTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.stdout, self.stderr = StringIO(), StringIO()

    def model(self, chunks: list[list[AIMessageChunk]]) -> ChunkedModel:
        return ChunkedModel(
            responses=[AIMessage(content="未启用流式")],
            chunks=chunks,
        )

    def records(self) -> list[dict[str, Any]]:
        paths = list(self.root.glob("*.jsonl"))
        self.assertEqual(len(paths), 1)
        return [json.loads(line) for line in paths[0].read_text().splitlines()]

    def test_first_text_is_flushed_before_model_finishes(self) -> None:
        flushed = Event()
        self.stdout = ObservedOutput("首段", flushed)
        model = self.model([[AIMessageChunk(content="首段"), AIMessageChunk(content="后段")]])

        def await_display() -> None:
            self.assertTrue(flushed.wait(5), "模型完成前，首段文本没有刷新")

        model.after_first_chunk = await_display
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        graph = build_graph(wrapper, [])
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            run_graph(graph, initial_state("回答", self.root), self.root, 16, "test")
        self.assertEqual(self.stdout.getvalue(), "首段后段\n")
        records = self.records()
        self.assertEqual(
            [record["event"] for record in records], ["start", "node.enter", "node", "end"]
        )
        result = next(record for record in records if record["event"] == "node")
        self.assertEqual(result["messages"][0]["data"]["content"], "首段后段")
        self.assertEqual(records[-1]["status"], "completed")

    def test_tool_fragments_assemble_and_checkpoint_has_complete_messages(self) -> None:
        received: list[str] = []

        @tool
        def read_note(name: str) -> str:
            """读取指定说明。"""
            received.append(name)
            return "说明内容"

        model = self.model(
            [
                [
                    AIMessageChunk(
                        content="准备读取",
                        tool_call_chunks=[
                            {"name": "read_note", "id": "call-1", "args": '{"name":', "index": 0}
                        ],
                    ),
                    AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {"name": None, "id": None, "args": '"notes"}', "index": 0}
                        ],
                    ),
                ],
                [AIMessageChunk(content="已"), AIMessageChunk(content="完成")],
            ]
        )
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        graph = build_graph(wrapper, [read_note], checkpointer=InMemorySaver())
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            run_graph(
                graph,
                initial_state("读取说明", self.root),
                self.root,
                16,
                "test",
                thread_id="streaming-test",
            )
        self.assertEqual(received, ["notes"])
        self.assertEqual(self.stdout.getvalue(), "准备读取\n已完成\n")
        self.assertEqual(self.stderr.getvalue().count('调用 read_note {"name": "notes"}'), 1)
        self.assertEqual(self.stderr.getvalue().count("工具返回 read_note，状态 success"), 1)
        messages = graph.get_state({"configurable": {"thread_id": "streaming-test"}}).values[
            "messages"
        ]
        self.assertEqual(
            [message.type for message in messages], ["system", "human", "ai", "tool", "ai"]
        )
        self.assertEqual(messages[-1].content, "已完成")
        self.assertEqual(
            [record["node"] for record in self.records() if record["event"] == "node"],
            ["model", "tools", "model"],
        )

    def test_failure_after_visible_chunk_ends_line_and_records_error(self) -> None:
        flushed = Event()
        self.stdout = ObservedOutput("部分文本", flushed)
        model = self.model([[AIMessageChunk(content="部分文本")]])

        def fail_after_display() -> None:
            self.assertTrue(flushed.wait(5), "失败前应已显示首段文本")
            raise TimeoutError("测试流中断")

        model.after_first_chunk = fail_after_display
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        graph = build_graph(wrapper, [])
        with (
            redirect_stdout(self.stdout),
            redirect_stderr(self.stderr),
            self.assertRaises(TimeoutError),
        ):
            run_graph(graph, initial_state("回答", self.root), self.root, 16, "test")
        self.assertEqual(self.stdout.getvalue(), "部分文本\n")
        records = self.records()
        self.assertEqual([record["event"] for record in records], ["start", "node.enter", "end"])
        self.assertEqual(records[-1]["status"], "error")
        self.assertEqual(records[-1]["error_type"], "TimeoutError")

    def test_streamed_text_still_requires_final_response_validation(self) -> None:
        model = self.model(
            [[AIMessageChunk(content="截断文本", response_metadata={"finish_reason": "length"})]]
        )
        wrapper = Mock(spec=BaseChatModel)
        wrapper.bind_tools.return_value = model
        graph = build_graph(wrapper, [])
        with (
            redirect_stdout(self.stdout),
            redirect_stderr(self.stderr),
            self.assertRaises(ModelResponseError),
        ):
            run_graph(graph, initial_state("回答", self.root), self.root, 16, "test")
        self.assertEqual(self.stdout.getvalue(), "截断文本\n")
        self.assertEqual(self.records()[-1]["status"], "invalid_model_response")
