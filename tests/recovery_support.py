"""Fault injection only for tests; all execution still uses the production bridge."""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from task_agent.contracts import ListResult, WriteResult
from task_agent.workspace import Workspace


def fault_once(name: str) -> bool:
    marker = Path(os.environ["RECOVERY_MARKERS"]) / name
    if marker.exists():
        return False
    marker.write_text("injected\n")
    return True


def response(messages: Sequence[BaseMessage]) -> AIMessage:
    mode = os.environ["RECOVERY_MODE"]
    if mode == "model" and fault_once("model"):
        raise RuntimeError("injected model failure")
    if isinstance(messages[-1], ToolMessage):
        if mode == "after_tools" and fault_once("after_tools"):
            raise RuntimeError("injected model failure after persisted tools")
        return AIMessage(content="受控恢复完成。")
    if mode in {"write_crash", "after_tools", "partial"}:
        calls = [
            {
                "id": "write-1",
                "name": "write_file",
                "args": {"path": "outputs/report.md", "content": "one write\n", "overwrite": True},
            }
        ]
        if mode == "partial":
            calls.append({"id": "read-1", "name": "list_files", "args": {"path": "."}})
        return AIMessage(content="写入测试产物", tool_calls=calls)
    return AIMessage(
        content="", tool_calls=[{"id": "read-1", "name": "list_files", "args": {"path": "."}}]
    )


def controlled_model() -> BaseChatModel:
    model = Mock(spec=BaseChatModel)
    model.model_name = "controlled-recovery"
    model.bind_tools.return_value = RunnableLambda(response)
    return cast(BaseChatModel, model)


original_list = Workspace.list_files
original_write = Workspace.write_file


def failing_list(self: Workspace, path: str = ".", limit: int = 100) -> ListResult:
    if os.environ["RECOVERY_MODE"] in {"read", "partial"} and fault_once("read"):
        raise RuntimeError("injected unexpected read failure")
    return original_list(self, path, limit)


def crashing_write(
    self: Workspace, path: str, content: str, overwrite: bool = False
) -> WriteResult:
    result = original_write(self, path, content, overwrite)
    marker = Path(os.environ["RECOVERY_MARKERS"]) / "write-count"
    marker.write_text(marker.read_text() + "write\n" if marker.exists() else "write\n")
    if os.environ["RECOVERY_MODE"] == "write_crash":
        os._exit(86)
    return result


def main() -> int:
    from task_agent.bridge import main as bridge_main

    with (
        patch("task_agent.session_factory.create_model", side_effect=controlled_model),
        patch.object(Workspace, "list_files", failing_list),
        patch.object(Workspace, "write_file", crashing_write),
    ):
        return bridge_main()


if __name__ == "__main__":
    raise SystemExit(main())
