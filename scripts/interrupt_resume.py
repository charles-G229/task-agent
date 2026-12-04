"""Isolated, deterministic LangGraph interrupt experiment; never calls a model."""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import mkdtemp
from typing import Any, TypedDict, cast
from uuid import uuid4

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from langgraph.types import interrupt as pause
from psycopg import sql
from psycopg.rows import dict_row

from task_agent.workspace import Workspace


class State(TypedDict, total=False):
    proposal: str
    approved: bool
    result: str


class ExperimentError(ValueError):
    """Expected input/lifecycle error with no secret-bearing database text."""


def read_manifest(root: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((root / "experiment.json").read_text())
    if not re.fullmatch(r"ir_[0-9a-f]{32}", manifest["schema"]):
        raise ExperimentError("Invalid experiment schema")
    if manifest["workspace"] != str(root.resolve()):
        raise ExperimentError("Workspace differs from the experiment binding")
    return manifest


def record(root: Path, event: str) -> None:
    """Diagnostic events intentionally count replay; they are not business writes."""
    with (root / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"event": event, "pid": os.getpid()}) + "\n")


def events(root: Path) -> list[dict[str, Any]]:
    path = root / "events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def publish(root: Path, content: str) -> bool:
    """Stable output key + content comparison; isolated single-writer example."""
    workspace = Workspace(root)
    path = "outputs/report.md"
    if (root / path).exists():
        if workspace.read_file(path)["content"] != content:
            raise ExperimentError("Existing output differs; refusing overwrite")
        record(root, "write_deduplicated")
        return False
    workspace.write_file(path, content)
    record(root, "business_write")
    return True


def build_graph(
    root: Path, manifest: dict[str, Any], saver: PostgresSaver
) -> CompiledStateGraph[State, None, State, State]:
    workspace = Workspace(root)

    def approval(state: State) -> State:
        record(root, "approval_enter")
        if manifest["mode"] == "unsafe":
            # Deliberately wrong: approval has not been obtained, and this repeats.
            path = "outputs/report.md"
            before = workspace.read_file(path)["content"] if (root / path).exists() else ""
            workspace.write_file(path, before + state["proposal"], overwrite=True)
            record(root, "business_write")
        answer = pause({"question": "Publish this report?", "proposal": state["proposal"]})
        if type(answer) is not bool:
            raise ExperimentError("Confirmation must be a boolean")
        return {"approved": answer}

    def write(state: State) -> State:
        record(root, "write_enter")
        if not state["approved"]:
            return {"result": "rejected"}
        if manifest["mode"] == "safe":
            created = publish(root, state["proposal"])
            if manifest["fail_after_write"] and created:
                # The file exists, but this node's checkpoint has not committed.
                raise RuntimeError("simulated failure after file publication")
        return {"result": "published"}

    builder = StateGraph(State)
    builder.add_node("approval", approval)
    builder.add_node("write", write)
    builder.add_edge(START, "approval")
    builder.add_edge("approval", "write")
    builder.add_edge("write", END)
    return builder.compile(checkpointer=saver)


@contextmanager
def database(schema: str, *, create: bool = False) -> Iterator[PostgresSaver]:
    url = os.environ.get("AGENT_TEST_DATABASE_URL") or os.environ.get("AGENT_DATABASE_URL")
    if not url:
        raise ExperimentError("Set AGENT_TEST_DATABASE_URL or AGENT_DATABASE_URL")
    # No production tables/session catalogue are used. Each start owns a fresh schema.
    with psycopg.connect(
        url, autocommit=True, row_factory=dict_row, prepare_threshold=0, connect_timeout=5
    ) as connection:
        if create:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        saver = PostgresSaver(connection)
        if create:
            saver.setup()
        yield saver


def snapshot(
    graph: CompiledStateGraph[State, None, State, State], root: Path, config: RunnableConfig
) -> dict[str, Any]:
    state = graph.get_state(config)
    file = root / "outputs/report.md"
    return {
        "pid": os.getpid(),
        "thread_id": config["configurable"]["thread_id"],
        "checkpoint_id": state.config.get("configurable", {}).get("checkpoint_id"),
        "values": state.values,
        "next": list(state.next),
        "interrupts": [
            {"id": item.id, "value": item.value} for task in state.tasks for item in task.interrupts
        ],
        "task_errors": [task.error for task in state.tasks if task.error],
        "counts": dict(Counter(item["event"] for item in events(root))),
        "file": file.read_text() if file.exists() else None,
    }


def execute(action: str, root: Path, mode: str, decision: str, fail: bool) -> dict[str, Any]:
    root = root.resolve()
    if action == "start":
        # Never adopt an existing directory or report, even if it happens to look compatible.
        root.mkdir(parents=True, exist_ok=False)
        run_id = uuid4().hex
        manifest: dict[str, Any] = {
            "schema": f"ir_{run_id}",
            "thread_id": f"interrupt-experiment-{run_id}",
            "workspace": str(root),
            "mode": mode,
            "fail_after_write": fail,
        }
        (root / "experiment.json").write_text(json.dumps(manifest, indent=2) + "\n")
    else:
        manifest = read_manifest(root)
    with database(manifest["schema"], create=action == "start") as saver:
        if action == "cleanup":
            # Identifier is validated above; only this experiment's schema is removed.
            cast(psycopg.Connection[dict[str, Any]], saver.conn).execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(manifest["schema"]))
            )
            return {"schema_deleted": manifest["schema"], "workspace_retained": str(root)}
        graph = build_graph(root, manifest, saver)
        config: RunnableConfig = {"configurable": {"thread_id": manifest["thread_id"]}}
        before = snapshot(graph, root, config)
        outcome = "observed"
        if action == "start":
            graph.invoke({"proposal": "Deterministic report\n"}, config, durability="sync")
        elif action == "resume":
            if not before["interrupts"]:
                raise ExperimentError("This thread has no pending interrupt")
            try:
                graph.invoke(Command(resume=decision == "approve"), config, durability="sync")
            except RuntimeError as exc:
                if str(exc) != "simulated failure after file publication":
                    raise
                outcome = "simulated_failure"
        elif action == "recover":
            if before["interrupts"] or not before["task_errors"]:
                raise ExperimentError("Recovery requires a failed node, not a pending interrupt")
            graph.invoke(None, config, durability="sync")
        elif action == "probe-other-thread":
            other: RunnableConfig = {
                "configurable": {"thread_id": manifest["thread_id"] + "-other"}
            }
            other_root = root / "other-thread-probe"
            other_root.mkdir()
            other_graph = build_graph(other_root, manifest, saver)
            other_before = snapshot(other_graph, other_root, other)
            try:
                other_graph.invoke(Command(resume=True), other, durability="sync")
                outcome = "other_thread_returned"
            except Exception as exc:
                outcome = type(exc).__name__
            return {
                "outcome": outcome,
                "other_before": other_before,
                "other_after": snapshot(other_graph, other_root, other),
                "original_after": snapshot(graph, root, config),
            }
        return {"outcome": outcome, "before": before, "after": snapshot(graph, root, config)}


def verify(destination: Path) -> dict[str, Any]:
    """Every action is a fresh process; assertions are the semantic acceptance checks."""
    destination.mkdir(parents=True, exist_ok=True)
    observations: dict[str, Any] = {}

    def child(action: str, root: Path, *extra: str) -> dict[str, Any]:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.interrupt_resume",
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
        if completed.returncode:
            raise ExperimentError(f"Child {action} failed: {completed.stdout.strip()}")
        result: dict[str, Any] = json.loads(completed.stdout)
        return result

    for mode, decision, fail in [
        ("unsafe", "approve", False),
        ("unsafe", "reject", False),
        ("safe", "approve", False),
        ("safe", "reject", False),
        ("safe", "approve", True),
    ]:
        name = f"{mode}-{decision}" + ("-failure" if fail else "")
        root = destination / name
        scenario: dict[str, Any] = {}
        observations[name] = scenario
        try:
            scenario["start"] = child(
                "start", root, "--mode", mode, *(["--fail-after-write"] if fail else [])
            )
            paused = scenario["start"]["after"]
            assert paused["next"] == ["approval"] and len(paused["interrupts"]) == 1
            assert paused["values"] == {"proposal": "Deterministic report\n"}
            assert paused["counts"]["approval_enter"] == 1
            assert paused["file"] == ("Deterministic report\n" if mode == "unsafe" else None)
            scenario["inspect"] = child("inspect", root)
            restored = scenario["inspect"]["after"]
            assert restored["pid"] != paused["pid"]
            assert restored["checkpoint_id"] == paused["checkpoint_id"]
            assert restored["interrupts"] == paused["interrupts"]
            scenario["probe"] = child("probe-other-thread", root)
            probe = scenario["probe"]
            assert probe["outcome"] == "KeyError"
            assert probe["other_after"]["next"] == ["approval"]
            assert probe["other_before"]["values"] == {}
            assert probe["other_after"]["values"] == {}
            assert probe["original_after"]["checkpoint_id"] == paused["checkpoint_id"]
            assert probe["original_after"]["counts"] == paused["counts"]
            scenario["resume"] = child("resume", root, "--decision", decision)
            resumed = scenario["resume"]["after"]
            assert resumed["pid"] != restored["pid"]
            assert resumed["counts"]["approval_enter"] == 2
            assert resumed["values"]["approved"] is (decision == "approve")
            if fail:
                assert scenario["resume"]["outcome"] == "simulated_failure"
                assert resumed["next"] == ["write"] and resumed["task_errors"]
                scenario["recover"] = child("recover", root)
                resumed = scenario["recover"]["after"]
                assert resumed["counts"]["write_enter"] == 2
                assert resumed["counts"]["write_deduplicated"] == 1
            assert resumed["next"] == [] and resumed["interrupts"] == []
            expected_writes = 2 if mode == "unsafe" else int(decision == "approve")
            assert resumed["counts"].get("business_write", 0) == expected_writes
            assert resumed["file"] == ("Deterministic report\n" * expected_writes or None)
            assert resumed["values"]["result"] == (
                "published" if decision == "approve" else "rejected"
            )
            scenario["final_inspect"] = child("inspect", root)
            assert scenario["final_inspect"]["after"]["values"] == resumed["values"]
        finally:
            # Keep files and snapshots, remove only the owned database schema.
            if "start" in scenario:
                try:
                    scenario["cleanup"] = child("cleanup", root)
                except ExperimentError as exc:
                    scenario["cleanup_error"] = str(exc)
            report = {
                "versions": {
                    p: version(p)
                    for p in (
                        "langgraph",
                        "langgraph-checkpoint-postgres",
                        "langchain-deepseek",
                        "psycopg",
                    )
                },
                "model_called": False,
                "scenarios": observations,
            }
            (destination / "evidence.json").write_text(json.dumps(report, indent=2) + "\n")
    if any("cleanup_error" in item for item in observations.values()):
        raise ExperimentError("Schema cleanup failed; see evidence.json")
    return {"passed": len(observations), "evidence": str(destination / "evidence.json")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "start",
            "inspect",
            "resume",
            "recover",
            "probe-other-thread",
            "cleanup",
            "verify",
        ],
    )
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--mode", choices=["unsafe", "safe"], default="safe")
    parser.add_argument("--decision", choices=["approve", "reject"], default="approve")
    parser.add_argument("--fail-after-write", action="store_true")
    args = parser.parse_args()
    if args.action != "verify" and args.workspace is None:
        parser.error("--workspace is required")
    try:
        if args.action == "verify":
            result = verify(args.workspace or Path(mkdtemp(prefix="interrupt-evidence-")))
        else:
            result = execute(
                args.action, args.workspace, args.mode, args.decision, args.fail_after_write
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (psycopg.Error, OSError, ExperimentError, AssertionError) as exc:
        # Do not expose connection URLs/credentials through exception text.
        print(
            json.dumps(
                {
                    "error": type(exc).__name__,
                    "detail": str(exc)
                    if isinstance(exc, ExperimentError)
                    else "Experiment failed; check configuration or evidence",
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
