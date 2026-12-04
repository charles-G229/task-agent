"""Real PostgreSQL/process recovery through the TUI's production bridge protocol."""

import json
import os
from pathlib import Path
from unittest import skipUnless

from tests import test_tui_approval as approval_tests
from tests.test_tui_approval import BridgeProcess


@skipUnless(os.environ.get("AGENT_TEST_DATABASE_URL"), "需要真实PostgreSQL测试配置")
class PendingResumeTests(approval_tests.ApprovalPostgresTests):
    # Reuse isolated schema/connection setup, not the approval scenario.
    test_paused_process_exit_reopen_then_approve = None  # type: ignore[assignment]

    def launch(self, mode: str, thread: str | None = None) -> tuple[BridgeProcess, str]:
        self.environment.update(RECOVERY_MODE=mode, RECOVERY_MARKERS=str(self.root))
        process = BridgeProcess(self.environment, self.log, "tests.recovery_support")
        self.addCleanup(process.close)
        params: dict[str, object] = {
            "workspace": str(self.root),
            "trace_dir": str(self.root / "runs"),
        }
        if thread is not None:
            params["thread_id"] = thread
        state = process.request("initialize", **params)
        return process, str(state["thread_id"])

    def test_first_model_failure_restarts_without_duplicate_human_message(self) -> None:
        first, thread = self.launch("model")
        first.request("turn.start", text="recover model")
        self.assertEqual(first.finish()["status"], "error")
        first.close()
        second, _ = self.launch("model", thread)
        self.assertTrue(second.request("session.state")["pending"])
        second.request("turn.retry")
        self.assertEqual(second.finish()["status"], "completed")
        messages = second.request("session.state")["messages"]
        self.assertEqual(sum(message["role"] == "user" for message in messages), 1)

    def test_read_node_failure_restarts_and_completes(self) -> None:
        first, thread = self.launch("read")
        first.request("turn.start", text="recover read")
        failed = first.finish()
        self.assertEqual(failed["status"], "error")
        self.assertTrue(first.request("session.state")["pending"])
        first.close()
        second, _ = self.launch("read", thread)
        second.request("turn.retry")
        done = second.finish()
        self.assertEqual(done["status"], "completed")
        trace = list(map(json.loads, Path(done["trace_path"]).read_text().splitlines()))
        self.assertEqual(
            [row["node"] for row in trace if row["event"] == "node.enter"], ["tools", "model"]
        )

    def write_failure(self, mode: str) -> tuple[BridgeProcess, Path, int]:
        first, thread = self.launch(mode)
        first.request("turn.start", text="write recovery")
        approval = first.finish()["approval"]
        self.last_approval = approval
        first.request(
            "approval.respond",
            approved=True,
            **{key: approval[key] for key in ("thread_id", "interrupt_id", "batch_id")},
        )
        if mode == "write_crash":
            self.assertEqual(first.process.wait(timeout=15), 86)
        else:
            self.assertEqual(first.finish()["status"], "error")
        first.close()
        artifact = self.root / "outputs/report.md"
        self.assertEqual(artifact.read_text(), "one write\n")
        stamp = artifact.stat().st_mtime_ns
        second, _ = self.launch(mode, thread)
        return second, artifact, stamp

    def test_model_failure_after_saved_tools_does_not_reexecute_write(self) -> None:
        second, artifact, stamp = self.write_failure("after_tools")
        self.assertTrue(second.request("session.state")["pending"])
        second.request("turn.retry")
        self.assertEqual(second.finish()["status"], "completed")
        self.assertEqual(artifact.stat().st_mtime_ns, stamp)
        self.assertEqual((self.root / "write-count").read_text(), "write\n")

    def test_process_death_after_write_refuses_replay(self) -> None:
        self.check_refused("write_crash")

    def test_partially_successful_tool_batch_refuses_replay(self) -> None:
        self.check_refused("partial")

    def check_refused(self, mode: str) -> None:
        second, artifact, stamp = self.write_failure(mode)
        self.assertTrue(second.request("session.state")["pending"])
        for _ in range(2):
            second.request("turn.retry")
            done = second.finish()
            self.assertEqual(done["status"], "error")
            self.assertIn("拒绝自动重放", done["error"]["message"])
        second.request(
            "approval.respond",
            approved=True,
            **{key: self.last_approval[key] for key in ("thread_id", "interrupt_id", "batch_id")},
        )
        self.assertEqual(second.finish()["status"], "error")
        self.assertEqual(artifact.stat().st_mtime_ns, stamp)
        self.assertEqual((self.root / "write-count").read_text(), "write\n")
        self.assertTrue(second.request("session.state")["pending"])
