import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from langchain_core.messages import AIMessage, ToolMessage, message_to_dict

from scripts.trace_to_markdown import convert_trace, main, render_trace


class TraceTests(TestCase):
    def setUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "example.jsonl"

    def write_records(self, records: list[dict[str, object]]) -> None:
        self.path.write_text(
            "\n".join(json.dumps(record, ensure_ascii=False) for record in records),
            encoding="utf-8",
        )

    def test_tool_parameters_results_and_model_usage(self) -> None:
        response = AIMessage(
            content="查询窗口",
            tool_calls=[
                {
                    "name": "summarize_services",
                    "args": {"start_ms": 1795572000000},
                    "id": "call-1",
                }
            ],
            usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            response_metadata={"finish_reason": "tool_calls"},
        )
        result = ToolMessage(
            content='{"items": [{"service": "checkout", "error_percent": null}]}',
            tool_call_id="call-1",
            name="summarize_services",
        )
        self.write_records(
            [
                {
                    "event": "node",
                    "time": "now",
                    "node": "model",
                    "messages": [message_to_dict(response)],
                },
                {
                    "event": "node",
                    "time": "now",
                    "node": "tools",
                    "messages": [message_to_dict(result)],
                },
                {"event": "end", "time": "now", "status": "completed"},
            ]
        )
        document = render_trace(self.path)
        self.assertIn("2026-11-25T10:00:00+08:00", document)
        self.assertIn('"start_ms": 1795572000000', document)
        self.assertIn('"error_percent": null', document)
        self.assertEqual(document.count("调用 ID `call-1`"), 2)
        self.assertIn("输入 10 · 输出 5 · 合计 15", document)
        self.assertIn("状态 `completed`", document)

    def test_incomplete_and_invalid_records(self) -> None:
        self.write_records([{"event": "start", "time": "now", "model": "deepseek-flash"}])
        self.assertIn("尚无结束事件", render_trace(self.path))
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write('\n{"event":')
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            render_trace(self.path)

    def test_error_message_is_visible(self) -> None:
        self.write_records(
            [
                {
                    "event": "end",
                    "time": "now",
                    "status": "invalid_model_response",
                    "reason": "模型响应被截断",
                    "message": message_to_dict(AIMessage(content="部分答案")),
                }
            ]
        )
        document = render_trace(self.path)
        self.assertIn("模型响应被截断", document)
        self.assertIn("部分答案", document)

    def test_script_exports_selected_file(self) -> None:
        self.write_records([{"event": "end", "time": "now", "status": "completed"}])
        output = self.path.with_suffix(".md")
        with redirect_stdout(StringIO()):
            self.assertEqual(main([str(self.path)]), 0)
        self.assertIn("状态 `completed`", output.read_text(encoding="utf-8"))
        custom = self.path.parent / "report.md"
        with redirect_stdout(StringIO()):
            self.assertEqual(main([str(self.path), "--output", str(custom)]), 0)
        self.assertEqual(custom.read_bytes(), output.read_bytes())

    def test_export_preserves_source(self) -> None:
        self.write_records([{"event": "end", "time": "now", "status": "completed"}])
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "源记录相同"):
            convert_trace(self.path, self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_current_and_legacy_model_node_names(self) -> None:
        for name in ("model", "agent"):
            with self.subTest(node=name):
                self.write_records(
                    [
                        {
                            "event": "node",
                            "time": "now",
                            "node": name,
                            "messages": [message_to_dict(AIMessage(content="回答"))],
                        },
                        {"event": "end", "time": "now", "status": "completed"},
                    ]
                )
                self.assertIn("## 第 1 次模型调用", render_trace(self.path))
