"""Deterministic tool authorization gate; isolated CLI, not production TUI wiring."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import mkdtemp
from typing import Any, Literal, cast
from uuid import uuid4

import psycopg
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, message_to_dict
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from psycopg import sql

from scripts.interrupt_resume import ExperimentError, database, events, read_manifest, record
from task_agent.tools import build_tools
from task_agent.workspace import Workspace


class GateState(MessagesState):
    authorized_batch: str


GateGraph = CompiledStateGraph[GateState, None, GateState, GateState]


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def batch_request(calls: list[ToolCall], thread_id: str) -> dict[str, Any]:
    """Bind a whole ordered batch to exact IDs, names, arguments and thread."""
    if not calls or len({call["id"] for call in calls}) != len(calls):
        raise ExperimentError("Expected a nonempty batch with unique call IDs")
    normalized = []
    for call in calls:
        if not call["id"] or call["name"] not in {"write_file", "list_files"}:
            raise ExperimentError("Unsupported tool or missing call ID")
        normalized.append({"id": call["id"], "name": call["name"], "args": call["args"]})
    binding = {"thread_id": thread_id, "calls": normalized}
    return {**binding, "batch_id": hashlib.sha256(canonical(binding).encode()).hexdigest()}


def validate_decision(answer: object, expected: dict[str, Any]) -> bool:
    if not isinstance(answer, dict) or type(answer.get("approved")) is not bool:
        raise ExperimentError("Decision requires an explicit boolean approved value")
    if canonical({key: value for key, value in answer.items() if key != "approved"}) != canonical(
        expected
    ):
        raise ExperimentError("Authorization does not match thread/call IDs/names/arguments")
    return bool(answer["approved"])


def pending(state: GateState) -> list[ToolCall]:
    last = state["messages"][-1]
    if not isinstance(last, AIMessage) or not last.tool_calls:
        raise ExperimentError("Expected pending AIMessage tool_calls")
    return last.tool_calls


def build_gate(
    root: Path, saver: BaseCheckpointSaver[Any], *, read_only: bool = False
) -> GateGraph:
    tools_by_name = {tool.name: tool for tool in build_tools(Workspace(root))}

    def model(state: GateState) -> dict[str, Any]:
        record(root, "model_enter")
        if isinstance(state["messages"][-1], HumanMessage):
            calls: list[ToolCall] = (
                [{"id": "read-1", "name": "list_files", "args": {}, "type": "tool_call"}]
                if read_only
                else [
                    {
                        "id": f"write-{index}",
                        "name": "write_file",
                        "type": "tool_call",
                        "args": {
                            "path": f"outputs/report-{index}.md",
                            "content": f"Report {index}\n",
                        },
                    }
                    for index in (1, 2)
                ]
            )
            return {"messages": [AIMessage(content="", tool_calls=calls)]}
        replies = [message for message in state["messages"] if isinstance(message, ToolMessage)]
        return {
            "messages": [
                AIMessage(
                    content="Batch results: "
                    + ", ".join(f"{message.tool_call_id}={message.status}" for message in replies)
                )
            ]
        }

    def approval_gate(
        state: GateState, config: RunnableConfig
    ) -> Command[Literal["tools", "model"]]:
        record(root, "gate_enter")  # Diagnostic only; never a business file write.
        calls = pending(state)
        request = batch_request(calls, config["configurable"]["thread_id"])
        # Application policy: only writes require human confirmation in this experiment.
        approved = True
        if any(call["name"] == "write_file" for call in calls):
            approved = validate_decision(interrupt(request), request)
        if approved:
            return Command(update={"authorized_batch": request["batch_id"]}, goto="tools")
        return Command(
            update={
                "authorized_batch": "",
                "messages": [
                    ToolMessage(
                        content="User rejected the entire batch; tool was not executed",
                        tool_call_id=call["id"],
                        name=call["name"],
                        status="error",
                    )
                    for call in calls
                ],
            },
            goto="model",
        )

    def tools(state: GateState, config: RunnableConfig) -> dict[str, Any]:
        calls = pending(state)
        request = batch_request(calls, config["configurable"]["thread_id"])
        if state.get("authorized_batch") != request["batch_id"]:
            raise ExperimentError("Tools refused a batch without matching authorization")
        record(root, "tools_enter")
        replies: list[ToolMessage] = []
        for call in calls:
            record(root, "tool_call:" + str(call["id"]))
            reply = tools_by_name[call["name"]].invoke({**call, "type": "tool_call"})
            if not isinstance(reply, ToolMessage):
                raise ExperimentError("Tool did not return a ToolMessage")
            replies.append(reply)
            if call["name"] == "write_file" and reply.status == "success":
                record(root, "business_write")
        return {"messages": replies, "authorized_batch": ""}

    def route(state: GateState) -> str:
        last = state["messages"][-1]
        return "approval_gate" if isinstance(last, AIMessage) and last.tool_calls else END

    builder = StateGraph(GateState)
    builder.add_node("model", model)
    builder.add_node("approval_gate", approval_gate)
    builder.add_node("tools", tools)
    builder.add_edge(START, "model")
    builder.add_conditional_edges("model", route, {"approval_gate": "approval_gate", END: END})
    # No unconditional approval_gate -> tools edge: rejection bypasses tools entirely.
    builder.add_edge("tools", "model")
    return builder.compile(checkpointer=saver)


def observe(graph: GateGraph, root: Path, config: RunnableConfig) -> dict[str, Any]:
    state = graph.get_state(config)
    return {
        "pid": os.getpid(),
        "thread_id": config["configurable"]["thread_id"],
        "checkpoint_id": state.config.get("configurable", {}).get("checkpoint_id"),
        "next": list(state.next),
        "interrupts": [
            {"id": item.id, "value": item.value} for task in state.tasks for item in task.interrupts
        ],
        "messages": [message_to_dict(message) for message in state.values.get("messages", [])],
        "counts": dict(Counter(item["event"] for item in events(root))),
        "files": {path.name: path.read_text() for path in sorted((root / "outputs").glob("*.md"))},
    }


def execute(
    action: str,
    root: Path,
    decision: str | None = None,
    request_path: Path | None = None,
    *,
    read_only: bool = False,
) -> dict[str, Any]:
    root = root.resolve()
    if action == "start":
        root.mkdir(parents=True, exist_ok=False)
        run_id = uuid4().hex
        manifest: dict[str, Any] = {
            "schema": f"ir_{run_id}",
            "workspace": str(root),
            "thread_id": "gate-" + run_id,
            "read_only": read_only,
        }
        (root / "experiment.json").write_text(json.dumps(manifest, indent=2))
    else:
        manifest = read_manifest(root)
    with database(manifest["schema"], create=action == "start") as saver:
        if action == "cleanup":
            cast(psycopg.Connection[dict[str, Any]], saver.conn).execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(manifest["schema"]))
            )
            return {"schema_deleted": manifest["schema"]}
        graph = build_gate(root, saver, read_only=manifest["read_only"])
        config: RunnableConfig = {"configurable": {"thread_id": manifest["thread_id"]}}
        before = observe(graph, root, config)
        if action == "start":
            graph.invoke(
                {
                    "messages": [HumanMessage(content="Prepare the sample report batch")],
                    "authorized_batch": "",
                },
                config,
                durability="sync",
            )
        elif action == "resume":
            if len(before["interrupts"]) != 1 or decision not in {"approve", "reject"}:
                raise ExperimentError("Expected one pending interrupt and an explicit decision")
            expected = before["interrupts"][0]["value"]
            supplied = json.loads((request_path or root / "request.json").read_text())
            answer = {**supplied, "approved": decision == "approve"}
            validate_decision(
                answer, expected
            )  # Reject stale/mutated requests before consuming them.
            graph.invoke(Command(resume=answer), config, durability="sync")
        after = observe(graph, root, config)
        if action == "start" and after["interrupts"]:
            (root / "request.json").write_text(
                json.dumps(after["interrupts"][0]["value"], indent=2)
            )
        return {"before": before, "after": after}


def verify(destination: Path) -> dict[str, Any]:
    destination.mkdir(parents=True, exist_ok=True)
    cases: dict[str, Any] = {}

    def child(action: str, root: Path, *extra: str, expected_error: bool = False) -> dict[str, Any]:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.tool_authorization_gate",
                action,
                "--workspace",
                str(root),
                *extra,
            ],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        assert result.returncode == (1 if expected_error else 0), result.stdout
        return cast(dict[str, Any], json.loads(result.stdout))

    for name in ("approve", "reject", "read-only"):
        root = destination / name
        case: dict[str, Any] = {}
        cases[name] = case
        try:
            case["start"] = child("start", root, *(["--read-only"] if name == "read-only" else []))
            paused = case["start"]["after"]
            if name != "read-only":
                assert paused["next"] == ["approval_gate"] and paused["files"] == {}
                assert paused["counts"] == {"model_enter": 1, "gate_enter": 1}
                assert len(paused["interrupts"]) == 1
                calls = paused["messages"][-1]["data"]["tool_calls"]
                payload = paused["interrupts"][0]["value"]
                assert payload == batch_request(calls, paused["thread_id"])
                assert len(calls) == 2
                case["inspect"] = child("inspect", root)
                restored = case["inspect"]["after"]
                assert restored["pid"] != paused["pid"]
                assert restored["checkpoint_id"] == paused["checkpoint_id"]
                assert restored["interrupts"] == paused["interrupts"]
                # A stale/foreign/edited authorization must not consume the pending interrupt.
                for mutation in ("thread", "id", "args"):
                    tampered = json.loads(json.dumps(payload))
                    if mutation == "thread":
                        tampered["thread_id"] += "-other"
                    elif mutation == "id":
                        tampered["calls"][0]["id"] = "unapproved-call"
                    else:
                        tampered["calls"][0]["args"]["content"] = "unapproved content"
                    path = root / f"wrong-{mutation}.json"
                    path.write_text(json.dumps(tampered))
                    case[f"reject-{mutation}"] = child(
                        "resume",
                        root,
                        "--decision",
                        name,
                        "--request",
                        str(path),
                        expected_error=True,
                    )
                case["after_mismatch"] = child("inspect", root)
                unchanged = case["after_mismatch"]["after"]
                assert unchanged["checkpoint_id"] == paused["checkpoint_id"]
                assert unchanged["counts"] == paused["counts"] and unchanged["files"] == {}
                case["resume"] = child("resume", root, "--decision", name)
                final = case["resume"]["after"]
                assert final["pid"] != paused["pid"]
            else:
                final = paused
            assert final["next"] == [] and final["interrupts"] == []
            messages = final["messages"]
            assert messages[-1]["type"] == "ai" and messages[-1]["data"]["tool_calls"] == []
            replies = [message["data"] for message in messages if message["type"] == "tool"]
            if name == "read-only":
                assert [reply["tool_call_id"] for reply in replies] == ["read-1"]
                assert final["counts"] == {
                    "model_enter": 2,
                    "gate_enter": 1,
                    "tools_enter": 1,
                    "tool_call:read-1": 1,
                }
                assert final["files"] == {}
            else:
                assert [reply["tool_call_id"] for reply in replies] == ["write-1", "write-2"]
                assert all(
                    reply["status"] == ("success" if name == "approve" else "error")
                    for reply in replies
                )
                assert final["counts"] == (
                    {
                        "model_enter": 2,
                        "gate_enter": 2,
                        "tools_enter": 1,
                        "tool_call:write-1": 1,
                        "tool_call:write-2": 1,
                        "business_write": 2,
                    }
                    if name == "approve"
                    else {"model_enter": 2, "gate_enter": 2}
                )
                assert final["files"] == (
                    {"report-1.md": "Report 1\n", "report-2.md": "Report 2\n"}
                    if name == "approve"
                    else {}
                )
            case["final_inspect"] = child("inspect", root)
            assert case["final_inspect"]["after"]["messages"] == messages
        finally:
            if "start" in case:
                try:
                    case["cleanup"] = child("cleanup", root)
                except (AssertionError, subprocess.SubprocessError):
                    case["cleanup_error"] = "Failed to clean owned schema"
            (destination / "evidence.json").write_text(
                json.dumps(
                    {
                        "versions": {
                            p: version(p)
                            for p in (
                                "langgraph",
                                "langgraph-checkpoint-postgres",
                                "langchain-deepseek",
                                "langchain-core",
                            )
                        },
                        "real_model_called": False,
                        "cases": cases,
                    },
                    indent=2,
                )
            )
    assert all("cleanup" in case for case in cases.values())
    return {"passed": len(cases), "evidence": str(destination / "evidence.json")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "inspect", "resume", "cleanup", "verify"])
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--decision", choices=["approve", "reject"])
    parser.add_argument("--request", type=Path)
    parser.add_argument("--read-only", action="store_true")
    args = parser.parse_args()
    if args.action != "verify" and args.workspace is None:
        parser.error("--workspace is required")
    if args.action == "resume" and args.decision is None:
        parser.error("resume requires explicit --decision approve or reject")
    if not __debug__ and args.action == "verify":
        parser.error("verify requires assertions enabled; do not use python -O")
    try:
        result = (
            verify(args.workspace or Path(mkdtemp(prefix="gate-evidence-")))
            if args.action == "verify"
            else execute(
                args.action, args.workspace, args.decision, args.request, read_only=args.read_only
            )
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ExperimentError, psycopg.Error, OSError, AssertionError) as exc:
        print(
            json.dumps(
                {
                    "error": type(exc).__name__,
                    "detail": str(exc)
                    if isinstance(exc, ExperimentError)
                    else "Experiment failed; inspect configuration/evidence",
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
