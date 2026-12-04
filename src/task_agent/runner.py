import json
import sys
from collections.abc import Callable, Generator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Any, TextIO, cast
from uuid import uuid4

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    AnyMessage,
    ToolMessage,
    message_to_dict,
)
from langchain_core.messages.utils import MessageLikeRepresentation
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.graph.message import add_messages
from langgraph.types import Command

from .approval import pending_approval
from .graph import AgentGraph, AgentState, ModelResponseError

RunObserver = Callable[[str, dict[str, object]], None]


class RunCancelled(Exception):
    """Cancellation requested; stream cleanup has completed before this escapes."""


def write_record(log: TextIO, event: str, **fields: object) -> None:
    record = {"event": event, "time": datetime.now(UTC).isoformat(), **fields}
    log.write(json.dumps(record, ensure_ascii=False) + "\n")
    log.flush()


def show_message(message: AnyMessage, *, show_text: bool = True) -> None:
    if isinstance(message, AIMessage):
        for call in message.tool_calls:
            arguments = json.dumps(call["args"], ensure_ascii=False)
            print(f"调用 {call['name']} {arguments}", file=sys.stderr, flush=True)
        if show_text and not message.tool_calls:
            print(str(message.text), flush=True)
    elif isinstance(message, ToolMessage):
        print(f"工具返回 {message.name}，状态 {message.status}", file=sys.stderr, flush=True)


def run_graph(
    graph: AgentGraph,
    state: AgentState | Command[Any] | None,
    trace_dir: Path,
    recursion_limit: int,
    model_name: str,
    *,
    thread_id: str | None = None,
    observer: RunObserver | None = None,
    cancel: Event | None = None,
) -> Path:
    config: RunnableConfig = {"recursion_limit": recursion_limit}
    input_messages = state["messages"] if isinstance(state, dict) else []
    messages: list[AnyMessage] = list(input_messages)
    session_fields: dict[str, object] = {}
    if thread_id is not None:
        config["configurable"] = {"thread_id": thread_id}
        snapshot = graph.get_state(config)
        workspace_root = (
            (state.get("workspace_root") if isinstance(state, dict) else None)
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
            "resuming": state is None or isinstance(state, Command),
            "approval_response": isinstance(state, Command),
            "checkpoint_id": snapshot.config.get("configurable", {}).get("checkpoint_id"),
            "workspace_root": workspace_root,
        }
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}.jsonl"
    with path.open("x", encoding="utf-8") as log:
        path.chmod(0o600)
        if observer is None:
            print(f"执行记录 {path.resolve()}", file=sys.stderr, flush=True)
        write_record(
            log,
            "start",
            model=model_name,
            recursion_limit=recursion_limit,
            messages=[message_to_dict(item) for item in messages],
            **session_fields,
        )
        streamed_text = False
        try:
            if observer is not None:
                observer("turn.started", {"trace_path": str(path.resolve())})
            if cancel is not None and cancel.is_set():
                raise RunCancelled()
            with closing(
                cast(
                    Generator[object, None, None],
                    graph.stream(
                        state,
                        config,
                        stream_mode=["messages", "updates", "custom"],
                        version="v1",
                        durability="sync" if thread_id else None,
                    ),
                )
            ) as events:
                for event in events:
                    if cancel is not None and cancel.is_set():
                        raise RunCancelled()
                    # 多模式的 v1 输出是 (模式名, 该模式的数据)。
                    mode, payload = cast(tuple[str, object], event)
                    if mode == "custom":
                        data = cast(dict[str, object], payload)
                        if data.get("event") == "node.enter":
                            write_record(log, "node.enter", node=data["node"])
                        if data.get("event") == "tools.started" and observer is not None:
                            observer("tools.started", data)
                        continue
                    if mode == "messages":
                        chunk, metadata = cast(tuple[AnyMessage, dict[str, object]], payload)
                        # 完整消息由 updates 展示，只有模型的增量文本在这里即时刷新。
                        if (
                            metadata.get("langgraph_node") == "model"
                            and isinstance(chunk, AIMessageChunk)
                            and chunk.text
                        ):
                            if observer is None:
                                print(str(chunk.text), end="", flush=True)
                            else:
                                observer("text.delta", {"text": str(chunk.text)})
                            streamed_text = True
                        continue
                    update = cast(dict[str, dict[str, list[AnyMessage]]], payload)
                    for node, result in update.items():
                        if node == "__interrupt__":
                            # Snapshot after stream closure is the durable approval source.
                            continue
                        node_messages = result.get("messages", [])
                        write_record(
                            log,
                            "node",
                            node=node,
                            messages=[message_to_dict(item) for item in node_messages],
                        )
                        if node == "model" and streamed_text and observer is None:
                            print(flush=True)
                        for message in node_messages:
                            if observer is None:
                                show_message(
                                    message, show_text=not (node == "model" and streamed_text)
                                )
                            else:
                                observer("node.message", {"message": message})
                        if node == "model":
                            streamed_text = False
        except (KeyboardInterrupt, RunCancelled):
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
        finally:
            if streamed_text and observer is None:
                print(flush=True)
        approval = pending_approval(graph.get_state(config)) if thread_id else None
        if approval is not None:
            write_record(log, "approval", approval=approval)
            if observer is not None:
                observer("turn.interrupted", {"approval": approval, "trace_path": str(path)})
            else:
                print("此会话等待工具确认，请在 TUI 中打开该会话批准或拒绝。", file=sys.stderr)
        write_record(log, "end", status="waiting_approval" if approval else "completed")
    return path
