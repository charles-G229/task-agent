"""Offline behavioral tests: publication revisions, transport failures, two-way cursors."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from task_agent_devtools.coordination import Manifest, Queue, Result, TaskSpec
from task_agent_devtools.handoffs import Delivery, Delta, Handoffs, Sync, load_handoffs


class HandoffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "handoffs.json"
        self.store = Handoffs(self.path)

    def delivery(self, request: str = "d1") -> Delivery:
        return Delivery(
            request_id=request,
            task_id="TASK",
            batch_id="B",
            attempt_id="A",
            owner="offline-test",
            goal="bounded goal",
            capability="a real artifact",
            entrypoints=["outputs/report.md"],
            validation={
                "passed": ["bytes checked"],
                "failed": [],
                "skipped": [],
                "not_run": ["external transport"],
            },
            limitations=["offline only"],
            next_step="review",
            evidence=["fixture"],
            execution="succeeded",
            scope_result="partial",
            kind="controlled_test",
        )

    def sync(self, request: str = "s1") -> Sync:
        return Sync(
            request_id=request,
            trigger="stage",
            inbound=Delta(
                position="turn-1",
                summary="Question, not a development order",
                sources=["fixture/turn-1"],
                category="discussion",
            ),
            outbound=Delta(
                position="commit-1",
                summary="Engineering evidence",
                sources=["fixture/commit-1"],
                category="engineering",
            ),
        )

    def test_versions_and_semantic_duplicate(self) -> None:
        first = self.store.publish(self.delivery())["entry"]
        self.assertFalse(self.store.publish(self.delivery())["created"])
        self.assertFalse(self.store.publish(self.delivery("different-request"))["created"])
        changed = self.delivery().model_copy(update={"capability": "new capability"})
        with self.assertRaises(ValueError):
            self.store.publish(changed)
        revised = self.store.publish(changed.model_copy(update={"request_id": "d2"}))["entry"]
        self.assertEqual(revised["revision"], 2)
        self.assertEqual(load_handoffs(self.path).entries[0].id, first["id"])

    def test_notification_failure_does_not_rerun_execution(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        attempt = self.store.claim(eid, "send1")["attempt"]["id"]
        self.store.receipt(eid, attempt, "retryable_failure", "controlled pre-send failure")
        self.assertFalse(self.store.claim(eid, "send1")["dispatch_allowed"])
        retry = Handoffs(self.path).claim(eid, "send2")["attempt"]["id"]
        self.store.receipt(eid, retry, "confirmed", "offline receiver turn id")
        self.assertFalse(self.store.claim(eid, "send3")["dispatch_allowed"])
        state = load_handoffs(self.path)
        self.assertEqual(len(state.entries), 1)
        self.assertEqual(state.entries[0].payload["attempt_id"], "A")
        self.assertEqual(len(state.entries[0].attempts), 2)

    def test_policy_denial_is_not_retried(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        aid = self.store.claim(eid, "send")["attempt"]["id"]
        self.store.receipt(eid, aid, "policy_denied", "controlled approval rejection")
        self.assertFalse(self.store.claim(eid, "different")["dispatch_allowed"])
        with self.assertRaises(ValueError):
            self.store.receipt(eid, aid, "confirmed", "invented late success")

    def test_crash_unknown_requires_reconciliation_not_resend(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        aid = self.store.claim(eid, "send")["attempt"]["id"]
        self.assertFalse(Handoffs(self.path).claim(eid, "new")["dispatch_allowed"])
        self.store.receipt(eid, aid, "unknown", "transport result lost")
        self.assertFalse(self.store.claim(eid, "again")["dispatch_allowed"])
        self.store.receipt(eid, aid, "confirmed", "read-back same marker")
        self.assertEqual(load_handoffs(self.path).entries[0].notification, "confirmed")

    def test_independent_positions_partial_resume_and_noop(self) -> None:
        sync = self.sync()
        eid = self.store.sync(sync)["entry"]["id"]
        self.assertFalse(self.store.sync(sync.model_copy(update={"trigger": "manual"}))["created"])
        aid = self.store.claim(eid, "send")["attempt"]["id"]
        self.store.receipt(eid, aid, "sent_unconfirmed", "transport accepted")
        self.assertEqual(load_handoffs(self.path).positions, {})
        self.assertEqual(self.store.work()["inbound"][0]["id"], eid)
        self.store.merge(eid, "ignored discussion; fixture repository review receipt")
        self.assertEqual(self.store.work()["inbound"], [])
        self.assertEqual(load_handoffs(self.path).positions, {"project-learning:inbound": "turn-1"})
        self.store.receipt(eid, aid, "confirmed", "read-back turn-2")
        no_change = self.store.sync(sync.model_copy(update={"request_id": "s2"}))
        self.assertEqual(no_change["reason"], "no_change")
        self.assertFalse((self.root / "project/records.json").exists())

    def test_denied_outbound_keeps_inbound_and_blocks_blind_new_sync(self) -> None:
        eid = self.store.sync(self.sync())["entry"]["id"]
        aid = self.store.claim(eid, "send")["attempt"]["id"]
        self.store.receipt(eid, aid, "policy_denied", "fixture policy denial")
        self.store.merge(eid, "confirmed learning feedback locally merged; fixture")
        self.assertNotIn("project-learning:outbound", load_handoffs(self.path).positions)
        with self.assertRaises(ValueError):
            self.store.sync(self.sync("try-new-id"))

    def test_echo_origin_and_stale_cursor(self) -> None:
        published = self.store.publish(self.delivery())["entry"]["id"]
        aid = self.store.claim(published, "send")["attempt"]["id"]
        self.store.receipt(published, aid, "confirmed", "fixture receiver")
        echo = Sync(
            request_id="echo",
            trigger="manual",
            inbound=Delta(
                position="t1",
                summary="Receipt only",
                sources=["fixture/receipt"],
                category="echo",
                origin_id=published,
            ),
        )
        eid = self.store.sync(echo)["entry"]["id"]
        self.assertFalse(self.store.claim(eid, "echo-send")["dispatch_allowed"])
        self.store.merge(eid, "ignored known receipt; no project mutation")
        with self.assertRaises(ValueError):
            self.store.sync(self.sync())
        self.assertEqual(len(load_handoffs(self.path).entries), 2)

    def test_stage_reconcile_and_completion_idempotence(self) -> None:
        q = Queue(self.root / "state.json")
        q.init(
            Manifest(
                id="B",
                request_id="b",
                title="offline",
                authorization="fixture",
                workspace=str(self.root),
                tasks=[
                    TaskSpec(
                        id="TASK",
                        request_id="t",
                        title="task",
                        instructions="controlled failure",
                        required_checks=["check"],
                    )
                ],
            )
        )
        attempt = q.claim("B", "q1", "offline")["attempt"]["id"]
        q.bind(attempt, "offline")
        result = Result(status="failed", changes="fixture", error="controlled", next_step="stop")
        file = self.root / "result.json"
        file.write_text(result.model_dump_json())
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "task_agent_devtools.coordination",
                "--state",
                str(q.path),
                "submit",
                "--attempt",
                attempt,
                "--result",
                str(file),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(process.stdout)["stage_handoffs"]["created"], 2)
        self.assertEqual(self.store.reconcile(q.path)["created"], 0)
        event = load_handoffs(self.path).entries[0]
        delivery = self.delivery().model_copy(update={"attempt_id": attempt})
        eid = self.store.publish(delivery)["entry"]["id"]
        pending = self.store.work()["stages"]
        self.assertEqual(
            next(s for s in pending if s["event"]["id"] == event.id)["delivery_ids"], [eid]
        )
        self.store.complete_stage(event.id, eid, "offline sync checked: no new source")
        self.store.complete_stage(event.id, eid, "offline sync checked: no new source")
        self.assertNotIn(event.id, [s["event"]["id"] for s in self.store.work()["stages"]])
        with self.assertRaises(ValueError):
            self.store.complete_stage(event.id, eid, "changed evidence")
        self.assertEqual(load_handoffs(self.path).entries[0].stage_result["delivery_id"], eid)
        self.assertTrue(load_handoffs(self.path).entries[0].stage_completed)

    def test_secret_redaction_and_corrupt_store(self) -> None:
        d = self.delivery().model_copy(update={"capability": "api_key=sk-testsecretvalue"})
        self.store.publish(d)
        self.assertNotIn("sk-testsecretvalue", self.path.read_text())
        self.path.write_text("broken")
        with self.assertRaises(ValueError):
            self.store.publish(self.delivery("new"))
        self.assertEqual(self.path.read_text(), "broken")

    def test_existing_rejection_can_hold_without_fake_send_attempt(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        self.store.hold(eid, "previous tool rejection; not retried")
        self.assertFalse(self.store.claim(eid, "attempt-bypass")["dispatch_allowed"])
        entry = load_handoffs(self.path).entries[0]
        self.assertEqual(entry.attempts, [])
        self.assertEqual(entry.notification, "held_policy")

    def test_accepted_or_unknown_send_cannot_be_downgraded_to_retry(self) -> None:
        for index, outcome in enumerate(("sent_unconfirmed", "unknown")):
            eid = self.store.publish(
                self.delivery(f"d{index}").model_copy(update={"task_id": f"T{index}"})
            )["entry"]["id"]
            aid = self.store.claim(eid, f"send-{index}")["attempt"]["id"]
            self.store.receipt(eid, aid, outcome, "original transport evidence")
            with self.assertRaises(ValueError):
                self.store.receipt(eid, aid, "retryable_failure", "timeout is not non-delivery")
            self.assertFalse(self.store.claim(eid, f"retry-{index}")["dispatch_allowed"])
            if outcome == "unknown":
                # Older on-disk attempts only stored the latest receipt.
                with self.store.transaction() as state:
                    legacy = self.store.find(state, eid).attempts[0]
                    del legacy["receipts"]
            self.store.receipt(eid, aid, "confirmed", "readback evidence")
            entry = next(e for e in load_handoffs(self.path).entries if e.id == eid)
            self.assertEqual(len(entry.attempts[0]["receipts"]), 2)
            self.assertEqual(
                entry.attempts[0]["receipts"][0]["evidence"], "original transport evidence"
            )

    def test_review_preserves_restriction_and_is_replay_safe(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        self.store.hold(eid, "prior platform denial")
        first = self.store.review(
            eid, "review-1", "current-operator", "continue_local", "user resumed development"
        )
        self.assertFalse(first["dispatch_allowed"])
        self.assertFalse(
            self.store.review(
                eid, "review-1", "current-operator", "continue_local", "user resumed development"
            )["recorded"]
        )
        with self.assertRaises(ValueError):
            self.store.review(
                eid, "review-1", "current-operator", "retain_restriction", "different"
            )
        entry = load_handoffs(self.path).entries[0]
        self.assertEqual(entry.notification, "held_policy")
        self.assertEqual(entry.reviews[0]["restriction"], "prior platform denial")
        self.assertEqual(entry.attempts, [])
        self.assertFalse(self.store.claim(eid, "still-blocked")["dispatch_allowed"])
        self.assertEqual(self.store.work()["notifications"][0]["next_action"], "retain_restriction")

    def test_review_cannot_release_denied_or_uncertain_delivery(self) -> None:
        for i, outcome in enumerate(("policy_denied", "unknown", "sent_unconfirmed", "sending")):
            eid = self.store.publish(
                self.delivery(f"d-{i}").model_copy(update={"task_id": f"T-{i}"})
            )["entry"]["id"]
            aid = self.store.claim(eid, f"send-{i}")["attempt"]["id"]
            if outcome != "sending":
                self.store.receipt(eid, aid, outcome, "fixture evidence")
            self.store.review(
                eid,
                f"review-{i}",
                "operator",
                "reconcile_delivery",
                "new request is not platform clearance",
            )
            self.assertFalse(self.store.claim(eid, f"again-{i}")["dispatch_allowed"])
        self.assertEqual(
            [n["next_action"] for n in self.store.work()["notifications"]],
            ["retain_restriction"] + ["reconcile_delivery"] * 3,
        )

    def test_cli_work_and_review_replay(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        self.store.hold(eid, "fixture restriction")
        command = [sys.executable, "-m", "task_agent_devtools.handoffs", "--state", str(self.path)]
        args = [
            "review",
            "--id",
            eid,
            "--request-id",
            "r",
            "--operator",
            "fixture",
            "--decision",
            "continue_local",
            "--evidence",
            "fixture user request",
        ]
        for expected in (True, False):
            run = subprocess.run(command + args, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(run.stdout)["recorded"], expected)
        before = self.path.read_bytes()
        run = subprocess.run(command + ["work"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout)["notifications"][0]["notification"], "held_policy")
        self.assertEqual(before, self.path.read_bytes())

    def test_notification_retry_exhaustion(self) -> None:
        eid = self.store.publish(self.delivery())["entry"]["id"]
        for i in range(2):
            aid = self.store.claim(eid, f"send{i}")["attempt"]["id"]
            self.store.receipt(eid, aid, "retryable_failure", "fixture failure before send")
        self.assertFalse(self.store.claim(eid, "third")["dispatch_allowed"])


if __name__ == "__main__":
    unittest.main()
