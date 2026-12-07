"""Test-only deterministic model through the production bridge, never demo transport."""

from collections.abc import Sequence
from typing import cast
from unittest.mock import Mock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda


def response(messages: Sequence[BaseMessage]) -> AIMessage:
    if isinstance(messages[-1], ToolMessage):
        replies = [message for message in messages if isinstance(message, ToolMessage)]
        latest = replies[-2:]
        if any(message.status == "error" for message in latest):
            return AIMessage(content="操作已拒绝，报告未写入。")
        return AIMessage(content="报告已保存：outputs/report-1.md、outputs/report-2.md。")
    question = next(
        message.text for message in reversed(messages) if isinstance(message, HumanMessage)
    )
    if "read-only" in question:
        return AIMessage(
            content="", tool_calls=[{"id": "read-1", "name": "list_files", "args": {"path": "."}}]
        )
    return AIMessage(
        content="准备写入两份报告，等待确认。",
        tool_calls=[
            {
                "id": f"write-{index}",
                "name": "write_file",
                "args": {"path": f"outputs/report-{index}.md", "content": f"Report {index}\n"},
            }
            for index in (1, 2)
        ],
    )


def controlled_model() -> BaseChatModel:
    model = Mock(spec=BaseChatModel)
    model.model_name = "controlled-approval-e2e"
    model.bind_tools.return_value = RunnableLambda(response)
    return cast(BaseChatModel, model)


def main() -> int:
    from task_agent.bridge import main as bridge_main

    with patch("task_agent.session_factory.create_model", side_effect=controlled_model):
        return bridge_main()


if __name__ == "__main__":
    raise SystemExit(main())
