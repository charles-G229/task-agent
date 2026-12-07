"""Local development coordination ledger; never executes an Agent or a shell task."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

MAX_BYTES = 8 * 1024 * 1024
Status = Literal["pending", "running", "succeeded", "failed", "cancelled", "blocked"]
Outcome = Literal["succeeded", "failed", "cancelled", "blocked"]


def now() -> str:
    return datetime.now(UTC).isoformat()


def redact(text: str) -> str:
    """Remove common credentials before persisting any user-controlled text."""
    text = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", text)
    key = r"\b[A-Za-z0-9_]*(?:api[_-]?key|token|password|secret|authorization)\b"
    text = re.sub(
        rf"(?i)({key}[\"']?\s*[=:]\s*)([\"'])(.*?)\2",
        r"\1\2[REDACTED]\2",
        text,
    )
    text = re.sub(
        rf"(?i)({key}[\"']?\s*[=:]\s*)(?![\"'])[^\s,;\"'}}]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(r"\b(?:sk-|ghp_)[A-Za-z0-9_-]{8,}", "[REDACTED]", text)
    return re.sub(r"(\w+://[^\s/:]+:)[^\s@]+(@)", r"\1[REDACTED]\2", text)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_max_length=6000)


class Evidence(Record):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Check(Record):
    name: str
    status: Literal["passed", "failed", "skipped", "not_run"]
    exit_code: int | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class Result(Record):
    status: Outcome
    changes: str
    validation: list[Check] = Field(default_factory=list)
    artifacts: list[Evidence] = Field(default_factory=list)
    commits: list[str] = Field(default_factory=list)
    error: str = ""
    next_step: str
    verified_at: str = ""


class TaskSpec(Record):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
    request_id: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1)
    instructions: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    max_attempts: int = Field(default=2, ge=1, le=2)
    retry_safe: bool = False
    required_artifacts: list[str] = Field(default_factory=list)
    required_checks: list[str] = Field(min_length=1)
    requires_review: bool = True


class Manifest(Record):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
    request_id: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1)
    authorization: str = Field(min_length=1)
    workspace: str
    tasks: list[TaskSpec] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_graph(self) -> "Manifest":
        ids = [task.id for task in self.tasks]
        requests = [task.request_id for task in self.tasks]
        if len(set(ids)) != len(ids) or len(set(requests)) != len(requests):
            raise ValueError("duplicate task or request ID")
        done: set[str] = set()
        pending = {task.id: set(task.depends_on) for task in self.tasks}
        for task in self.tasks:
            if len(set(task.required_checks)) != len(task.required_checks):
                raise ValueError("duplicate required checks")
            for path in task.required_artifacts:
                safe_relative(path, "outputs")
        while pending:
            ready = {key for key, deps in pending.items() if deps <= done}
            if not ready:
                raise ValueError("missing or cyclic dependency")
            done.update(ready)
            pending = {key: deps for key, deps in pending.items() if key not in ready}
        return self


class Attempt(Record):
    id: str
    claim_request_id: str
    number: int
    owner: str
    executor_id: str = ""
    started_at: str
    ended_at: str = ""
    status: Status = "running"
    result: Result | None = None


class Task(TaskSpec):
    status: Status = "pending"
    blocked_reason: str = ""
    user_acceptance: Literal["pending", "not_required", "accepted", "rejected"] = "pending"
    review_note: str = ""
    attempts: list[Attempt] = Field(default_factory=list)


class Batch(Record):
    id: str
    request_id: str
    title: str
    authorization: str
    workspace: str
    created_at: str
    manifest_hash: str
    tasks: list[Task]


class State(Record):
    schema_version: Literal[1] = 1
    updated_at: str = ""
    batches: list[Batch] = Field(default_factory=list)


def safe_relative(value: str, folder: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or len(path.parts) < 2 or path.parts[0] != folder:
        raise ValueError(f"evidence must be below {folder}/")
    if any(part.startswith(".") or part in {"api_key", "credentials"} for part in path.parts):
        raise ValueError("private evidence path is not allowed")
    return path


def no_symlinks(path: Path) -> None:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("symbolic links are not allowed")


def read_json(path: Path) -> str:
    no_symlinks(path)
    with path.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("record exceeds size limit")
    return raw.decode("utf-8")


def load_state(path: Path) -> State:
    no_symlinks(path)
    if not path.exists():
        return State()
    return State.model_validate_json(read_json(path))


def clean_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [clean_value(item) for item in value]
    if isinstance(value, dict):
        return {key: clean_value(item) for key, item in value.items()}
    return value


def clean_model(model: Record) -> dict[str, Any]:
    return dict(clean_value(model.model_dump()))


class Queue:
    def __init__(self, path: Path) -> None:
        self.path = path.absolute()

    @contextmanager
    def transaction(self) -> Iterator[State]:
        no_symlinks(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = self.path.with_suffix(".lock")
        no_symlinks(lock)
        with lock.open("a", encoding="utf-8") as handle:
            os.chmod(lock, 0o600)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("queue is busy; retry the same request ID") from error
            state = load_state(self.path)
            yield state
            state.updated_at = now()
            raw = json.dumps(clean_model(state), ensure_ascii=False, indent=2).encode()
            if len(raw) > MAX_BYTES:
                raise ValueError("queue is full; archive before adding more batches")
            fd, name = tempfile.mkstemp(prefix=".state-", dir=self.path.parent)
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(raw)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(name, self.path)
                directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                if os.path.exists(name):
                    os.unlink(name)

    def init(self, manifest: Manifest) -> dict[str, Any]:
        manifest = Manifest.model_validate(clean_model(manifest))
        workspace = Path(manifest.workspace)
        no_symlinks(workspace)
        if not workspace.is_absolute() or not workspace.is_dir():
            raise ValueError("workspace must be an existing absolute directory")
        digest = hashlib.sha256(manifest.model_dump_json().encode()).hexdigest()
        with self.transaction() as state:
            for batch in state.batches:
                if batch.id == manifest.id or batch.request_id == manifest.request_id:
                    if batch.manifest_hash != digest:
                        raise ValueError("batch ID/request reused with different manifest")
                    return {"created": False, "batch": batch.model_dump()}
            used = {task.request_id for batch in state.batches for task in batch.tasks}
            if any(task.request_id in used for task in manifest.tasks):
                raise ValueError("task request already belongs to another batch")
            batch = Batch(
                **manifest.model_dump(exclude={"tasks"}),
                created_at=now(),
                manifest_hash=digest,
                tasks=[
                    Task(
                        **task.model_dump(),
                        user_acceptance=("pending" if task.requires_review else "not_required"),
                    )
                    for task in manifest.tasks
                ],
            )
            state.batches.append(batch)
            return {"created": True, "batch": batch.model_dump()}

    @staticmethod
    def batch(state: State, batch_id: str) -> Batch:
        for batch in state.batches:
            if batch.id == batch_id:
                return batch
        raise ValueError("unknown batch")

    @staticmethod
    def attempt(state: State, attempt_id: str) -> tuple[Batch, Task, Attempt]:
        for batch in state.batches:
            for task in batch.tasks:
                for attempt in task.attempts:
                    if attempt.id == attempt_id:
                        return batch, task, attempt
        raise ValueError("unknown attempt")

    @staticmethod
    def dependencies(batch: Batch) -> None:
        changed = True
        while changed:
            changed = False
            by_id = {task.id: task for task in batch.tasks}
            for task in batch.tasks:
                if task.status != "pending":
                    continue
                failed = [
                    dep
                    for dep in task.depends_on
                    if by_id[dep].status in {"failed", "blocked", "cancelled"}
                ]
                if failed:
                    task.status = "blocked"
                    task.blocked_reason = "Dependency did not succeed: " + ", ".join(failed)
                    changed = True

    def claim(self, batch_id: str, request_id: str, owner: str) -> dict[str, Any]:
        if not request_id.strip() or not owner.strip() or max(len(request_id), len(owner)) > 160:
            raise ValueError("claim request and owner required, at most 160 characters")
        with self.transaction() as state:
            batch = self.batch(state, batch_id)
            for other in state.batches:
                for task in other.tasks:
                    for attempt in task.attempts:
                        if attempt.claim_request_id == request_id:
                            if other.id != batch_id or attempt.owner != owner:
                                raise ValueError("claim request belongs to another batch/owner")
                            return {
                                "dispatch_allowed": False,
                                "reason": "request_replay",
                                "batch_id": other.id,
                                "task": task.model_dump(),
                                "attempt": attempt.model_dump(),
                            }
            for other in state.batches:
                for task in other.tasks:
                    if task.status == "running":
                        return {
                            "dispatch_allowed": False,
                            "reason": "running",
                            "batch_id": other.id,
                            "task": task.model_dump(),
                        }
            self.dependencies(batch)
            by_id = {task.id: task for task in batch.tasks}
            for task in batch.tasks:
                if task.status != "pending" or not all(
                    by_id[dep].status == "succeeded" for dep in task.depends_on
                ):
                    continue
                attempt = Attempt(
                    id=str(uuid4()),
                    claim_request_id=request_id,
                    number=len(task.attempts) + 1,
                    owner=owner,
                    started_at=now(),
                )
                task.status = "running"
                task.attempts.append(attempt)
                return {
                    "dispatch_allowed": True,
                    "batch_id": batch.id,
                    "workspace": batch.workspace,
                    "task": task.model_dump(),
                    "attempt": attempt.model_dump(),
                }
            return {
                "dispatch_allowed": False,
                "reason": "no_runnable",
                "batch_id": batch.id,
                "summary": dict(Counter(t.status for t in batch.tasks)),
            }

    def bind(self, attempt_id: str, executor_id: str) -> dict[str, Any]:
        if not executor_id.strip() or len(executor_id) > 160:
            raise ValueError("executor ID required, at most 160 characters")
        with self.transaction() as state:
            _, _, attempt = self.attempt(state, attempt_id)
            if attempt.executor_id and attempt.executor_id != executor_id:
                raise ValueError("attempt already bound to another executor")
            if attempt.status != "running":
                raise ValueError("cannot bind a finished attempt")
            attempt.executor_id = executor_id
            return attempt.model_dump()

    @staticmethod
    def verify(batch: Batch, task: Task, result: Result) -> None:
        root = Path(batch.workspace)
        names = [check.name for check in result.validation]
        if len(names) != len(set(names)):
            raise ValueError("duplicate validation check")
        for check in result.validation:
            if check.status == "passed" and (check.exit_code != 0 or not check.evidence):
                raise ValueError("passed check requires zero exit code and evidence")
            for evidence in check.evidence:
                Queue.verify_file(root, evidence, "evidence", log=True)
        for evidence in result.artifacts:
            if evidence.path not in task.required_artifacts:
                raise ValueError("artifact not declared in authorized task")
            Queue.verify_file(root, evidence, "outputs", log=False)
        for commit in result.commits:
            if not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise ValueError("commit must be a full SHA")
            completed = subprocess.run(
                ["git", "-C", str(root), "cat-file", "-t", commit],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if completed.returncode or completed.stdout.strip() != "commit":
                raise ValueError("commit evidence unavailable")
        if result.status == "succeeded":
            checks = {check.name: check for check in result.validation}
            if any(
                name not in checks or checks[name].status != "passed"
                for name in task.required_checks
            ):
                raise ValueError("required validation has not passed")
            if any(check.status != "passed" for check in result.validation):
                raise ValueError("success cannot contain failed, skipped or unrun checks")
            if not set(task.required_artifacts) <= {item.path for item in result.artifacts}:
                raise ValueError("required artifact evidence missing")
            if not result.changes.strip():
                raise ValueError("success requires change summary")
        elif not result.error.strip():
            raise ValueError("non-success requires an error or blocking reason")

    @staticmethod
    def verify_file(root: Path, evidence: Evidence, folder: str, *, log: bool) -> None:
        path = root / safe_relative(evidence.path, folder)
        no_symlinks(path)
        if not path.is_file():
            raise ValueError("evidence file unavailable")
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != evidence.sha256:
            raise ValueError("evidence size or SHA256 mismatch")
        if log:
            content = raw.decode("utf-8")
            if redact(content) != content:
                raise ValueError("validation log contains credentials; supply a redacted log")

    def submit(self, attempt_id: str, result: Result) -> dict[str, Any]:
        result = Result.model_validate(clean_model(result))
        result.verified_at = ""
        with self.transaction() as state:
            batch, task, attempt = self.attempt(state, attempt_id)
            if attempt.result is not None:
                if attempt.result.model_dump(exclude={"verified_at"}) != result.model_dump(
                    exclude={"verified_at"}
                ):
                    raise ValueError("conflicting result for finished attempt")
                return {"recorded": False, "task": task.model_dump()}
            if attempt.status != "running" or task.status != "running":
                raise ValueError("attempt is not running")
            if not attempt.executor_id:
                raise ValueError("bind an executor before submitting")
            self.verify(batch, task, result)
            result.verified_at = now()
            attempt.result = result
            attempt.status = result.status
            attempt.ended_at = now()
            task.status = result.status
            if (
                result.status == "failed"
                and task.retry_safe
                and len(task.attempts) < task.max_attempts
            ):
                task.status = "pending"
            if task.status == "blocked":
                task.blocked_reason = result.error
            self.dependencies(batch)
            return {"recorded": True, "task": task.model_dump()}

    def recover(self, attempt_id: str, reason: str, *, stopped: bool) -> dict[str, Any]:
        if not stopped or not reason.strip():
            raise ValueError("confirm external executor stopped and record reconciliation reason")
        reason = redact(reason[:6000])
        with self.transaction() as state:
            batch, task, attempt = self.attempt(state, attempt_id)
            if attempt.status != "running":
                raise ValueError("only a running attempt needs recovery")
            attempt.status = "blocked"
            attempt.ended_at = now()
            attempt.result = Result(
                status="blocked",
                changes="Recovery reconciliation",
                error=reason,
                next_step="Inspect side effects; create a new explicitly authorized task if needed",
            )
            task.status = "blocked"
            task.blocked_reason = reason
            self.dependencies(batch)
            return task.model_dump()

    def review(self, batch_id: str, task_id: str, decision: str, note: str) -> dict[str, Any]:
        if decision not in {"accepted", "rejected"} or not note.strip():
            raise ValueError("explicit user decision and source note required")
        with self.transaction() as state:
            batch = self.batch(state, batch_id)
            for task in batch.tasks:
                if task.id == task_id:
                    if not task.requires_review or task.status != "succeeded":
                        raise ValueError("task is not awaiting user review")
                    task.user_acceptance = "accepted" if decision == "accepted" else "rejected"
                    task.review_note = redact(note[:6000])
                    return task.model_dump()
            raise ValueError("unknown task")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path("runs/coordination/state.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--manifest", type=Path, required=True)
    claim = commands.add_parser("claim")
    claim.add_argument("--batch", required=True)
    claim.add_argument("--request-id", required=True)
    claim.add_argument("--owner", required=True)
    bind = commands.add_parser("bind")
    bind.add_argument("--attempt", required=True)
    bind.add_argument("--executor-id", required=True)
    submit = commands.add_parser("submit")
    submit.add_argument("--attempt", required=True)
    submit.add_argument("--result", type=Path, required=True)
    recover = commands.add_parser("recover")
    recover.add_argument("--attempt", required=True)
    recover.add_argument("--reason", required=True)
    recover.add_argument("--stopped", action="store_true")
    review = commands.add_parser("review")
    review.add_argument("--batch", required=True)
    review.add_argument("--task", required=True)
    review.add_argument("--decision", choices=["accepted", "rejected"], required=True)
    review.add_argument("--note", required=True)
    commands.add_parser("status")
    args = parser.parse_args(argv)
    queue = Queue(args.state)
    try:
        output: dict[str, Any]
        if args.command == "init":
            output = queue.init(Manifest.model_validate_json(read_json(args.manifest)))
        elif args.command == "claim":
            output = queue.claim(args.batch, args.request_id, args.owner)
        elif args.command == "bind":
            output = queue.bind(args.attempt, args.executor_id)
        elif args.command == "submit":
            output = queue.submit(args.attempt, Result.model_validate_json(read_json(args.result)))
        elif args.command == "recover":
            output = queue.recover(args.attempt, args.reason, stopped=args.stopped)
        elif args.command == "review":
            output = queue.review(args.batch, args.task, args.decision, args.note)
        else:
            output = load_state(args.state).model_dump()
        if args.command == "submit":
            # Persist a catch-up event; never send externally or roll back completed execution.
            from task_agent_devtools.handoffs import Handoffs

            try:
                output["stage_handoffs"] = Handoffs(
                    args.state.with_name("handoffs.json")
                ).reconcile(args.state)
            except (OSError, ValueError):
                output["stage_handoffs"] = {"pending_reconcile": True}
        # Serialization must happen after value redaction, so JSON stays parseable.
        print(json.dumps(clean_value(output), ensure_ascii=False))
        return 0
    except (OSError, ValueError, ValidationError, subprocess.SubprocessError) as error:
        # Pydantic errors can echo the input: expose no raw input or filesystem exception.
        message = (
            "Invalid record"
            if isinstance(error, ValidationError)
            else (str(error)[:400] if type(error) is ValueError else type(error).__name__)
        )
        print(json.dumps({"error": redact(message)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
