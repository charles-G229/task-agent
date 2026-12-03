import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, cast
from uuid import uuid4

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage, message_to_dict
from langchain_core.messages.utils import MessageLikeRepresentation
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.graph.message import add_messages

from .graph import AgentGraph, AgentState, ModelResponseError


def write_record(log: TextIO, event: str, **fields: object) -> None:
    record = {"event": event, "time": datetime.now(UTC).isoformat(), **fields}
    log.write(json.dumps(record, ensure_ascii=False) + "\n")
    log.flush()


def show_message(message: AnyMessage) -> None:
    if isinstance(message, AIMessage):
        for call in message.tool_calls:
            arguments = json.dumps(call["args"], ensure_ascii=False)
            print(f"调用 {call['name']} {arguments}", file=sys.stderr)
        if not message.tool_calls:
            print(str(message.text))
    elif isinstance(message, ToolMessage):
        print(f"工具返回 {message.name}，状态 {message.status}", file=sys.stderr)


def run_graph(
    graph: AgentGraph,
    state: AgentState | None,
    trace_dir: Path,
    recursion_limit: int,
    model_name: str,
    *,
    thread_id: str | None = None,
) -> Path:
    config: RunnableConfig = {"recursion_limit": recursion_limit}
    input_messages = state["messages"] if state is not None else []
    messages: list[AnyMessage] = list(input_messages)
    session_fields: dict[str, object] = {}
    if thread_id is not None:
        config["configurable"] = {"thread_id": thread_id}
        snapshot = graph.get_state(config)
        workspace_root = (
            (state.get("workspace_root") if state else None)
            or snapshot.values.get("workspace_root")
            or (snapshot.metadata or {}).get("workspace_root")
        )
        config["metadata"] = {"workspace_root": workspace_root}
        messages = cast(
            list[AnyMessage],
            add_messages(
                snapshot.values.get("messages", []),
                cast(list[MessageLikeRepresentation], list(input_messages)),
            ),
        )
        session_fields = {
            "thread_id": thread_id,
            "resuming": state is None,
            "checkpoint_id": snapshot.config.get("configurable", {}).get("checkpoint_id"),
            "workspace_root": workspace_root,
        }
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}.jsonl"
    with path.open("x", encoding="utf-8") as log:
        path.chmod(0o600)
        print(f"执行记录 {path.resolve()}", file=sys.stderr)
        write_record(
            log,
            "start",
            model=model_name,
            recursion_limit=recursion_limit,
            messages=[message_to_dict(item) for item in messages],
            **session_fields,
        )
        try:
            for update in graph.stream(
                state, config, stream_mode="updates", durability="sync" if thread_id else None
            ):
                for node, result in update.items():
                    # updates 模式返回节点的部分状态。此图的节点只更新 messages。
                    node_messages = cast(list[AnyMessage], result["messages"])
                    write_record(
                        log,
                        "node",
                        node=node,
                        messages=[message_to_dict(item) for item in node_messages],
                    )
                    for message in node_messages:
                        show_message(message)
        except KeyboardInterrupt:
            write_record(log, "end", status="cancelled")
            raise
        except GraphRecursionError:
            write_record(log, "end", status="recursion_limit")
            raise
        except ModelResponseError as exc:
            write_record(
                log,
                "end",
                status="invalid_model_response",
                reason=str(exc),
                message=message_to_dict(exc.response),
            )
            raise
        except Exception as exc:
            write_record(log, "end", status="error", error_type=type(exc).__name__)
            raise
        write_record(log, "end", status="completed")
    return path
