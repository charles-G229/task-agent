"""Gate defenses beyond the cross-process PostgreSQL CLI acceptance scenarios."""

import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from scripts.interrupt_resume import ExperimentError, events
from scripts.tool_authorization_gate import batch_request, build_gate, validate_decision


class GateAuthorizationTests(TestCase):
    def calls(self) -> list[ToolCall]:
        return [
            {
                "id": "write-1",
                "name": "write_file",
                "type": "tool_call",
                "args": {"path": "outputs/a.md", "content": "a"},
            }
        ]

    def test_binding_rejects_any_edited_dimension_and_non_boolean(self) -> None:
        expected = batch_request(self.calls(), "thread-a")
        self.assertTrue(validate_decision({**expected, "approved": True}, expected))
        self.assertFalse(validate_decision({**expected, "approved": False}, expected))
        for field in ("thread_id", "id", "name", "args", "batch_id", "approved"):
            with self.subTest(field=field):
                altered = copy.deepcopy({**expected, "approved": True})
                if field in {"thread_id", "batch_id"}:
                    altered[field] = "changed"
                elif field == "args":
                    altered["calls"][0][field]["content"] = "changed"
                elif field == "approved":
                    altered[field] = "true"
                else:
                    altered["calls"][0][field] = "changed"
                with self.assertRaises(ExperimentError):
                    validate_decision(altered, expected)

    def test_gate_itself_rejects_unbound_resume_without_cli(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            graph = build_gate(root, InMemorySaver())
            config: RunnableConfig = {"configurable": {"thread_id": "thread-a"}}
            graph.invoke(
                {"messages": [HumanMessage(content="reports")], "authorized_batch": ""}, config
            )
            before = graph.get_state(config)
            request = copy.deepcopy(before.tasks[0].interrupts[0].value)
            request["calls"][0]["args"]["path"] = "outputs/unapproved.md"
            with self.assertRaises(ExperimentError):
                graph.invoke(Command(resume={**request, "approved": True}), config)
            self.assertFalse((root / "outputs").exists())
            self.assertEqual(
                [item["event"] for item in events(root)],
                ["model_enter", "gate_enter", "gate_enter"],
            )
            self.assertEqual(graph.get_state(config).next, ("approval_gate",))

    def test_invalid_batches_fail_closed(self) -> None:
        with self.assertRaises(ExperimentError):
            batch_request([], "thread-a")
        with self.assertRaises(ExperimentError):
            batch_request(self.calls() * 2, "thread-a")
        unknown = self.calls()
        unknown[0]["name"] = "delete_file"
        with self.assertRaises(ExperimentError):
            batch_request(unknown, "thread-a")

    def test_invalid_decisions_cannot_reach_tools(self) -> None:
        invalid_values: tuple[object, ...] = ("approve", "true", 1, None, [], {})
        for invalid in invalid_values:
            with self.subTest(value=invalid), TemporaryDirectory() as directory:
                root = Path(directory)
                graph = build_gate(root, InMemorySaver())
                config: RunnableConfig = {"configurable": {"thread_id": "invalid-decision"}}
                graph.invoke(
                    {"messages": [HumanMessage(content="reports")], "authorized_batch": ""}, config
                )
                request = graph.get_state(config).tasks[0].interrupts[0].value
                with self.assertRaises(ExperimentError):
                    graph.invoke(Command(resume={**request, "approved": invalid}), config)
                self.assertFalse((root / "outputs").exists())
                self.assertNotIn("tools_enter", [item["event"] for item in events(root)])

    def test_old_valid_approval_cannot_authorize_a_new_batch_on_same_thread(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            graph = build_gate(root, InMemorySaver())
            config: RunnableConfig = {"configurable": {"thread_id": "same-thread"}}
            graph.invoke(
                {"messages": [HumanMessage(content="reports")], "authorized_batch": ""}, config
            )
            request = graph.get_state(config).tasks[0].interrupts[0].value
            old_approval = {**request, "approved": True}
            graph.invoke(Command(resume=old_approval), config)
            self.assertEqual(graph.get_state(config).next, ())
            files_before = {path.name: path.read_text() for path in (root / "outputs").glob("*.md")}
            self.assertEqual(len(files_before), 2)
            new_calls = self.calls()
            new_calls[0]["id"] = "new-batch-write"
            new_calls[0]["args"] = {"path": "outputs/new.md", "content": "new batch"}
            # Seed a different deterministic model output on the completed same thread.
            # None executes this newly scheduled gate; it does not approve its interrupt.
            graph.update_state(
                config,
                {"messages": [AIMessage(content="", tool_calls=new_calls)], "authorized_batch": ""},
                as_node="model",
            )
            graph.invoke(None, config)
            request = graph.get_state(config).tasks[0].interrupts[0].value
            self.assertNotEqual(request["batch_id"], old_approval["batch_id"])
            with self.assertRaises(ExperimentError):
                graph.invoke(Command(resume=old_approval), config)
            self.assertEqual(
                files_before,
                {path.name: path.read_text() for path in (root / "outputs").glob("*.md")},
            )
            self.assertEqual([item["event"] for item in events(root)].count("tools_enter"), 1)
