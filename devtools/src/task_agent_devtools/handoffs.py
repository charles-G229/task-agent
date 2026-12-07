"""Local publication and bidirectional sync ledger. Never sends messages or runs agents."""

import argparse
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from task_agent_devtools.coordination import (
    MAX_BYTES,
    Record,
    clean_value,
    load_state,
    no_symlinks,
    now,
    read_json,
)

LEARNING = "01a23c94-9242-7e33-b06f-e2d78e86cb79"
CHATGPT = "6b03e59f-92b8-83ec-aebb-ad182b565fdb"
COORDINATOR = "01a23c94-450a-7de3-a58c-e3d7b729987c"


class Delivery(Record):
    request_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    batch_id: str = Field(min_length=1)
    attempt_id: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    goal: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    entrypoints: list[str] = Field(min_length=1)
    validation: dict[str, list[str]]
    limitations: list[str]
    next_step: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)
    execution: Literal["succeeded", "failed", "blocked", "cancelled", "partial"]
    scope_result: Literal["complete", "partial", "blocked"]
    user_acceptance: Literal["pending", "not_required"] = "pending"
    kind: Literal["project", "controlled_test", "batch_summary"] = "project"


class Delta(Record):
    previous: str = ""
    position: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    sources: list[str] = Field(min_length=1)
    category: Literal["engineering", "learning", "decision", "discussion", "echo"]
    origin_id: str = ""


class Sync(Record):
    request_id: str = Field(min_length=1)
    binding: Literal["project-learning"] = "project-learning"
    source_thread: Literal["01a23c94-450a-7de3-a58c-e3d7b729987c"] = COORDINATOR  # type: ignore[assignment]
    target_thread: Literal["6b03e59f-92b8-83ec-aebb-ad182b565fdb"] = CHATGPT  # type: ignore[assignment]
    trigger: Literal["stage", "manual"]
    outbound: Delta | None = None
    inbound: Delta | None = None


class Entry(Record):
    id: str
    request_id: str
    digest: str
    kind: Literal["delivery", "sync", "stage"]
    created_at: str
    payload: dict[str, Any]
    revision: int = 1
    target: str = ""
    notification: str = "pending"
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    inbound_status: str = "not_applicable"
    merge_receipt: str = ""
    notification_note: str = ""
    stage_completed: bool = False
    reviews: list[dict[str, str]] = Field(default_factory=list)
    stage_result: dict[str, str] = Field(default_factory=dict)


class Ledger(Record):
    schema_version: Literal[1] = 1
    updated_at: str = ""
    entries: list[Entry] = Field(default_factory=list)
    positions: dict[str, str] = Field(default_factory=dict)


def load_handoffs(path: Path) -> Ledger:
    no_symlinks(path)
    return Ledger.model_validate_json(read_json(path)) if path.exists() else Ledger()


class Handoffs:
    def __init__(self, path: Path) -> None:
        self.path = path.absolute()

    @contextmanager
    def transaction(self) -> Iterator[Ledger]:
        no_symlinks(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = self.path.with_suffix(".lock")
        no_symlinks(lock)
        with lock.open("a") as handle:
            os.chmod(lock, 0o600)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("handoff ledger busy") from exc
            state = load_handoffs(self.path)
            yield state
            state.updated_at = now()
            raw = json.dumps(clean_value(state.model_dump()), ensure_ascii=False, indent=2).encode()
            if len(raw) > MAX_BYTES:
                raise ValueError("handoff ledger size limit")
            fd, filename = tempfile.mkstemp(dir=self.path.parent, prefix=".handoff-")
            try:
                with os.fdopen(fd, "wb") as out:
                    out.write(raw)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(filename, self.path)
                directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                if os.path.exists(filename):
                    os.unlink(filename)

    @staticmethod
    def find(state: Ledger, entry_id: str) -> Entry:
        for entry in state.entries:
            if entry.id == entry_id:
                return entry
        raise ValueError("unknown handoff")

    @staticmethod
    def prepare(state: Ledger, request: str, payload: dict[str, Any]) -> tuple[str, Entry | None]:
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        for entry in state.entries:
            if entry.request_id == request:
                if entry.digest != digest:
                    raise ValueError("request ID content conflict")
                return digest, entry
        return digest, None

    def publish(self, delivery: Delivery) -> dict[str, Any]:
        if set(delivery.validation) != {"passed", "failed", "skipped", "not_run"}:
            raise ValueError("validation requires passed/failed/skipped/not_run")
        payload = dict(clean_value(delivery.model_dump()))
        with self.transaction() as state:
            digest, old = self.prepare(state, delivery.request_id, payload)
            if old:
                return {"created": False, "entry": old.model_dump()}
            versions = [
                e
                for e in state.entries
                if e.kind == "delivery"
                and e.payload["task_id"] == delivery.task_id
                and e.payload["batch_id"] == delivery.batch_id
            ]
            # A new request ID is not a new version when content did not change.
            body = {k: v for k, v in payload.items() if k != "request_id"}
            if versions and body == {
                k: v for k, v in versions[-1].payload.items() if k != "request_id"
            }:
                return {"created": False, "entry": versions[-1].model_dump()}
            entry = Entry(
                id=str(uuid4()),
                request_id=delivery.request_id,
                digest=digest,
                kind="delivery",
                created_at=now(),
                payload=payload,
                revision=len(versions) + 1,
                target=LEARNING,
            )
            state.entries.append(entry)
            return {"created": True, "entry": entry.model_dump()}

    def sync(self, sync: Sync) -> dict[str, Any]:
        payload = dict(clean_value(sync.model_dump()))
        # Trigger records provenance but does not change semantic identity.
        identity = {k: v for k, v in payload.items() if k != "trigger"}
        with self.transaction() as state:
            digest, old = self.prepare(state, sync.request_id, identity)
            if old:
                return {"created": False, "entry": old.model_dump()}
            active: dict[str, bool] = {}
            for direction in ("inbound", "outbound"):
                delta = getattr(sync, direction)
                key = f"{sync.binding}:{direction}"
                current = state.positions.get(key, "")
                active[direction] = delta is not None and delta.position != current
                if not active[direction]:
                    continue
                assert delta is not None
                if current != delta.previous:
                    raise ValueError("sync position conflict; reread before merging")
                if delta.category == "echo":
                    known = self.find(state, delta.origin_id)
                    if known.notification not in {"confirmed", "sent_unconfirmed"}:
                        raise ValueError("echo origin is not a sent publication")
                for entry in state.entries:
                    if entry.kind != "sync":
                        continue
                    previous = entry.payload.get(direction)
                    unresolved = (
                        entry.inbound_status == "pending"
                        if direction == "inbound"
                        else entry.notification not in {"confirmed", "not_required"}
                    )
                    if previous and unresolved:
                        raise ValueError("unresolved direction; resume its existing sync ID")
            if not any(active.values()):
                return {"created": False, "reason": "no_change"}
            entry = Entry(
                id=str(uuid4()),
                request_id=sync.request_id,
                digest=digest,
                kind="sync",
                created_at=now(),
                payload=payload,
                target=CHATGPT,
                notification="pending" if active["outbound"] else "not_required",
                inbound_status="pending" if active["inbound"] else "not_required",
            )
            state.entries.append(entry)
            return {"created": True, "entry": entry.model_dump()}

    def hold(self, entry_id: str, reason: str) -> dict[str, Any]:
        if not reason.strip():
            raise ValueError("hold reason required")
        with self.transaction() as state:
            entry = self.find(state, entry_id)
            if entry.notification not in {"pending", "retryable_failure", "held_policy"}:
                raise ValueError(
                    "in-flight or completed notification requires receipt reconciliation"
                )
            entry.notification = "held_policy"
            entry.notification_note = reason
            return {"entry": entry.model_dump()}

    def review(
        self, entry_id: str, request: str, operator: str, decision: str, evidence: str
    ) -> dict[str, Any]:
        """Record a continuation decision without granting transport permission."""
        if decision not in {"continue_local", "retain_restriction", "reconcile_delivery"}:
            raise ValueError("invalid review decision")
        if not all(value.strip() for value in (request, operator, evidence)):
            raise ValueError("review request, operator and evidence required")
        with self.transaction() as state:
            entry = self.find(state, entry_id)
            body = {
                "request_id": request,
                "operator": operator,
                "decision": decision,
                "evidence": evidence,
            }
            for candidate in state.entries:
                for previous in candidate.reviews:
                    if previous["request_id"] == request:
                        if candidate.id != entry_id or any(
                            previous[k] != v for k, v in body.items()
                        ):
                            raise ValueError("review request conflict")
                        return {"recorded": False, "entry": entry.model_dump()}
            entry.reviews.append(
                {
                    **body,
                    "recorded_at": now(),
                    "notification": entry.notification,
                    "restriction": entry.notification_note,
                }
            )
            return {"recorded": True, "entry": entry.model_dump(), "dispatch_allowed": False}

    def work(self) -> dict[str, Any]:
        """Read actionable local work and reconciliation needs; never claim a send."""
        state = load_handoffs(self.path)
        stages = []
        notifications = []
        inbound = []
        for entry in state.entries:
            if entry.kind == "sync" and entry.inbound_status == "pending":
                inbound.append(
                    {
                        "id": entry.id,
                        "delta": entry.payload["inbound"],
                        "next_action": "review_and_merge_with_evidence",
                    }
                )
            if entry.kind == "stage" and not entry.stage_completed:
                deliveries = [
                    e.id
                    for e in state.entries
                    if e.kind == "delivery"
                    and all(
                        e.payload[k] == entry.payload[k]
                        for k in ("batch_id", "task_id", "attempt_id")
                    )
                ]
                stages.append(
                    {
                        "event": entry.model_dump(),
                        "delivery_ids": deliveries,
                        "next_action": "publish_or_reuse_delivery_then_sync_and_stage_done",
                    }
                )
            if entry.kind != "stage" and entry.notification not in {"confirmed", "not_required"}:
                status = entry.notification
                action = (
                    "retain_restriction"
                    if status in {"held_policy", "policy_denied"}
                    else "reconcile_delivery"
                    if status in {"sending", "unknown", "sent_unconfirmed"}
                    else "attempt_limit_reached"
                    if len(entry.attempts) >= 2
                    else "claim_subject_to_current_authorization"
                )
                notifications.append(
                    {
                        "id": entry.id,
                        "kind": entry.kind,
                        "notification": status,
                        "next_action": action,
                        "note": entry.notification_note,
                        "reviews": entry.reviews,
                    }
                )
        return {
            "stages": stages,
            "inbound": inbound,
            "notifications": notifications,
            "positions": state.positions,
            "dispatch_allowed": False,
        }

    def claim(self, entry_id: str, request: str) -> dict[str, Any]:
        if not request.strip():
            raise ValueError("claim request required")
        with self.transaction() as state:
            entry = self.find(state, entry_id)
            if any(a["request_id"] == request for e in state.entries for a in e.attempts):
                return {"dispatch_allowed": False, "reason": "request_replay"}
            if (
                entry.notification not in {"pending", "retryable_failure"}
                or len(entry.attempts) >= 2
            ):
                return {"dispatch_allowed": False, "reason": entry.notification}
            attempt = {
                "id": str(uuid4()),
                "request_id": request,
                "started_at": now(),
                "ended_at": "",
                "outcome": "sending",
                "evidence": "",
            }
            entry.attempts.append(attempt)
            entry.notification = "sending"
            return {
                "dispatch_allowed": True,
                "attempt": attempt,
                "target": entry.target,
                "marker": f"[task-agent-handoff:{entry.id}]",
                "payload": entry.payload,
            }

    def receipt(
        self, entry_id: str, attempt_id: str, outcome: str, evidence: str
    ) -> dict[str, Any]:
        allowed = {"confirmed", "sent_unconfirmed", "retryable_failure", "policy_denied", "unknown"}
        if outcome not in allowed or not evidence.strip():
            raise ValueError("valid outcome and evidence required")
        with self.transaction() as state:
            entry = self.find(state, entry_id)
            attempt = next((a for a in entry.attempts if a["id"] == attempt_id), None)
            if attempt is None or attempt is not entry.attempts[-1]:
                raise ValueError("unknown or superseded attempt")
            if attempt["outcome"] == outcome and attempt["evidence"] == evidence:
                return {"recorded": False}
            if attempt["outcome"] not in {"sending", "sent_unconfirmed", "unknown"}:
                raise ValueError("terminal receipt conflict")
            if (
                attempt["outcome"] in {"sent_unconfirmed", "unknown"}
                and outcome == "retryable_failure"
            ):
                raise ValueError("uncertain/accepted send cannot become a retry permission")
            if "receipts" not in attempt and attempt["evidence"]:
                attempt["receipts"] = [
                    {
                        "outcome": attempt["outcome"],
                        "evidence": attempt["evidence"],
                        "recorded_at": attempt.get("ended_at", ""),
                    }
                ]
            attempt.setdefault("receipts", []).append(
                {"outcome": outcome, "evidence": evidence, "recorded_at": now()}
            )
            attempt.update(outcome=outcome, evidence=evidence, ended_at=now())
            entry.notification = outcome
            if outcome == "confirmed" and entry.kind == "sync":
                delta = Delta.model_validate(entry.payload["outbound"])
                key = f"{entry.payload['binding']}:outbound"
                if state.positions.get(key, "") != delta.previous:
                    raise ValueError("outbound position changed")
                state.positions[key] = delta.position
            return {"recorded": True, "entry": entry.model_dump()}

    def merge(self, entry_id: str, receipt: str) -> dict[str, Any]:
        if not receipt.strip():
            raise ValueError(
                "repository merge receipt or explicit ignored-source evidence required"
            )
        with self.transaction() as state:
            entry = self.find(state, entry_id)
            if entry.kind != "sync":
                raise ValueError("not a sync")
            if entry.inbound_status == "confirmed":
                if entry.merge_receipt != receipt:
                    raise ValueError("merge receipt conflict")
                return {"recorded": False}
            if entry.inbound_status != "pending":
                raise ValueError("no inbound delta")
            delta = Delta.model_validate(entry.payload["inbound"])
            key = f"{entry.payload['binding']}:inbound"
            if state.positions.get(key, "") != delta.previous:
                raise ValueError("inbound position changed")
            state.positions[key] = delta.position
            entry.inbound_status = "confirmed"
            entry.merge_receipt = receipt
            return {"recorded": True, "entry": entry.model_dump()}

    def complete_stage(self, entry_id: str, delivery_id: str, sync_evidence: str) -> dict[str, Any]:
        if not sync_evidence.strip():
            raise ValueError("sync result/no-change/blocked evidence required")
        with self.transaction() as state:
            event = self.find(state, entry_id)
            delivery = self.find(state, delivery_id)
            if event.kind != "stage" or delivery.kind != "delivery":
                raise ValueError("stage and delivery required")
            for key in ("batch_id", "task_id", "attempt_id"):
                if event.payload[key] != delivery.payload[key]:
                    raise ValueError("delivery does not match stage")
            receipt = f"delivery={delivery.id}; sync={sync_evidence}"
            if event.stage_completed and event.merge_receipt != receipt:
                raise ValueError("stage receipt conflict")
            event.stage_result = {"delivery_id": delivery.id, "sync_evidence": sync_evidence}
            event.stage_completed = True
            event.merge_receipt = receipt
            return {"entry": event.model_dump()}

    def reconcile(self, queue_path: Path) -> dict[str, Any]:
        queue = load_state(queue_path)
        created = 0
        with self.transaction() as state:
            for batch in queue.batches:
                for task in batch.tasks:
                    for attempt in task.attempts:
                        if attempt.result is None:
                            continue
                        request = f"stage:{batch.id}:{attempt.id}"
                        payload = {
                            "batch_id": batch.id,
                            "task_id": task.id,
                            "attempt_id": attempt.id,
                            "queue_state": str(queue_path.absolute()),
                            "execution": attempt.status,
                            "skills": ["queue-delivery", "bidirectional-stage-sync"],
                        }
                        digest, old = self.prepare(state, request, payload)
                        if old is None:
                            state.entries.append(
                                Entry(
                                    id=str(uuid4()),
                                    request_id=request,
                                    digest=digest,
                                    kind="stage",
                                    created_at=now(),
                                    payload=payload,
                                    notification="not_required",
                                )
                            )
                            created += 1
                if batch.tasks and all(t.status not in {"running", "pending"} for t in batch.tasks):
                    request = f"stage-summary:{batch.id}"
                    payload = {
                        "batch_id": batch.id,
                        "task_id": "__batch_summary__",
                        "attempt_id": "batch-summary",
                        "queue_state": str(queue_path.absolute()),
                        "execution": "batch_terminal",
                        "skills": ["queue-delivery", "bidirectional-stage-sync"],
                    }
                    digest, old = self.prepare(state, request, payload)
                    if old is None:
                        state.entries.append(
                            Entry(
                                id=str(uuid4()),
                                request_id=request,
                                digest=digest,
                                kind="stage",
                                created_at=now(),
                                payload=payload,
                                notification="not_required",
                            )
                        )
                        created += 1
            return {"created": created}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path("runs/coordination/handoffs.json"))
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("publish", "sync"):
        sub = subs.add_parser(name)
        sub.add_argument("--file", required=True, type=Path)
    hold = subs.add_parser("hold")
    hold.add_argument("--id", required=True)
    hold.add_argument("--reason", required=True)
    claim = subs.add_parser("claim")
    claim.add_argument("--id", required=True)
    claim.add_argument("--request-id", required=True)
    receipt = subs.add_parser("receipt")
    receipt.add_argument("--id", required=True)
    receipt.add_argument("--attempt", required=True)
    receipt.add_argument("--outcome", required=True)
    receipt.add_argument("--evidence", required=True)
    merge = subs.add_parser("merge")
    merge.add_argument("--id", required=True)
    merge.add_argument("--evidence", required=True)
    stage = subs.add_parser("stage")
    stage.add_argument("--queue-state", required=True, type=Path)
    done = subs.add_parser("stage-done")
    done.add_argument("--id", required=True)
    done.add_argument("--delivery", required=True)
    done.add_argument("--sync-evidence", required=True)
    review = subs.add_parser("review")
    review.add_argument("--id", required=True)
    review.add_argument("--request-id", required=True)
    review.add_argument("--operator", required=True)
    review.add_argument("--decision", required=True)
    review.add_argument("--evidence", required=True)
    subs.add_parser("work")
    subs.add_parser("status")
    args = parser.parse_args(argv)
    store = Handoffs(args.state)
    try:
        result: Any
        if args.command == "publish":
            result = store.publish(Delivery.model_validate_json(read_json(args.file)))
        elif args.command == "sync":
            result = store.sync(Sync.model_validate_json(read_json(args.file)))
        elif args.command == "review":
            result = store.review(
                args.id, args.request_id, args.operator, args.decision, args.evidence
            )
        elif args.command == "work":
            result = store.work()
        elif args.command == "hold":
            result = store.hold(args.id, args.reason)
        elif args.command == "claim":
            result = store.claim(args.id, args.request_id)
        elif args.command == "receipt":
            result = store.receipt(args.id, args.attempt, args.outcome, args.evidence)
        elif args.command == "merge":
            result = store.merge(args.id, args.evidence)
        elif args.command == "stage-done":
            result = store.complete_stage(args.id, args.delivery, args.sync_evidence)
        elif args.command == "stage":
            result = store.reconcile(args.queue_state)
        else:
            result = load_handoffs(args.state).model_dump()
        print(json.dumps(clean_value(result), ensure_ascii=False))
        return 0
    except (ValueError, OSError):
        print('{"error":"Invalid handoff operation; original state preserved"}', file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
