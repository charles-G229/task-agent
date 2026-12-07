"""Persistent coordination transactions, evidence and recovery boundaries."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from task_agent_devtools.coordination import Evidence, Manifest, Queue, Result, load_state, redact


class CoordinationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "state.json"
        self.queue = Queue(self.path)
        (self.root / "outputs").mkdir()
        (self.root / "evidence").mkdir()

    def manifest(self, *, retry: bool = True) -> Manifest:
        return Manifest.model_validate(
            {
                "id": "batch",
                "request_id": "batch-request",
                "title": "Authorized demo",
                "authorization": "User requested controlled execution",
                "workspace": str(self.root),
                "tasks": [
                    dict(
                        id=key,
                        request_id=f"task-{key}",
                        title=key,
                        instructions=f"Create {key}",
                        depends_on=deps,
                        required_checks=["check"],
                        required_artifacts=[f"outputs/{key}.txt"],
                        retry_safe=retry,
                    )
                    for key, deps in [("A", []), ("B", ["A"]), ("F", []), ("D", ["F"]), ("C", [])]
                ],
            }
        )

    def evidence(self, path: str, text: str) -> Evidence:
        (self.root / path).write_text(text)
        return Evidence(path=path, sha256=hashlib.sha256(text.encode()).hexdigest())

    def success(self, key: str) -> Result:
        artifact = self.evidence(f"outputs/{key}.txt", key)
        log = self.evidence(f"evidence/{key}.log", "verified output\n")
        return Result.model_validate(
            dict(
                status="succeeded",
                changes="Created file",
                validation=[
                    dict(name="check", status="passed", exit_code=0, evidence=[log.model_dump()])
                ],
                artifacts=[artifact.model_dump()],
                next_step="Continue",
            )
        )

    def claim(self, request: str) -> tuple[str, str]:
        data = self.queue.claim("batch", request, "owner")
        self.assertTrue(data["dispatch_allowed"])
        attempt = data["attempt"]["id"]
        self.queue.bind(attempt, "executor")
        return data["task"]["id"], attempt

    def test_dependencies_retries_and_restart_replay(self) -> None:
        manifest = self.manifest()
        self.assertTrue(self.queue.init(manifest)["created"])
        self.assertFalse(self.queue.init(manifest)["created"])
        for key in ["A", "B"]:
            actual, attempt = self.claim(f"claim-{key}")
            self.assertEqual(actual, key)
            result = self.success(key)
            self.assertTrue(self.queue.submit(attempt, result)["recorded"])
            self.queue = Queue(self.path)
            self.assertFalse(self.queue.submit(attempt, result)["recorded"])
            replay = self.queue.claim("batch", f"claim-{key}", "owner")
            self.assertFalse(replay["dispatch_allowed"])
            self.assertEqual(replay["attempt"]["id"], attempt)
        failed = Result(
            status="failed",
            changes="Attempted F",
            error="controlled failure",
            next_step="Retry if authorized",
        )
        for number in [1, 2]:
            key, attempt = self.claim(f"claim-F-{number}")
            self.assertEqual(key, "F")
            self.queue.submit(attempt, failed)
        key, attempt = self.claim("claim-C")
        self.assertEqual(key, "C")
        self.queue.submit(attempt, self.success(key))
        data = self.queue.claim("batch", "stop", "owner")
        self.assertEqual(data["reason"], "no_runnable")
        tasks = {t.id: t for t in load_state(self.path).batches[0].tasks}
        self.assertEqual(tasks["D"].status, "blocked")
        self.assertEqual(tasks["F"].status, "failed")
        self.assertEqual(len(tasks["F"].attempts), 2)
        self.assertEqual(tasks["A"].user_acceptance, "pending")
        self.queue.review("batch", "A", "accepted", "User explicitly accepted in task X")
        self.assertEqual(load_state(self.path).batches[0].tasks[0].user_acceptance, "accepted")

    def test_running_is_global_and_recovery_does_not_retry_side_effects(self) -> None:
        self.queue.init(self.manifest())
        key, attempt = self.claim("first")
        self.evidence(f"outputs/{key}.txt", "side effect already occurred")
        queue = Queue(self.path)
        self.assertEqual(queue.claim("batch", "second", "other")["reason"], "running")
        with self.assertRaises(ValueError):
            queue.claim("batch", "first", "other")
        with self.assertRaises(ValueError):
            queue.recover(attempt, "worker unconfirmed", stopped=False)
        queue.recover(
            attempt, "worker stopped, reconcile output before new authorization", stopped=True
        )
        tasks = load_state(self.path).batches[0].tasks
        self.assertEqual(tasks[0].status, "blocked")
        self.assertEqual(tasks[1].status, "blocked")
        self.assertEqual(len(tasks[0].attempts), 1)
        self.assertEqual(queue.claim("batch", "third", "owner")["task"]["id"], "F")

    def test_success_requires_bound_executor_hashes_and_all_checks(self) -> None:
        self.queue.init(self.manifest())
        claimed = self.queue.claim("batch", "claim", "owner")
        attempt = claimed["attempt"]["id"]
        good = self.success("A")
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, good)
        self.queue.bind(attempt, "executor")
        bad = good.model_copy(deep=True)
        bad.validation[0].status = "skipped"
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, bad)
        bad = good.model_copy(deep=True)
        bad.artifacts[0].sha256 = "0" * 64
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, bad)
        bad = good.model_copy(deep=True)
        bad.validation = []
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, bad)
        self.assertEqual(load_state(self.path).batches[0].tasks[0].status, "running")
        self.queue.submit(attempt, good)
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, good.model_copy(update={"changes": "conflict"}))

    def test_manifest_dag_request_conflicts_and_opt_in_retry(self) -> None:
        manifest = self.manifest(retry=False)
        self.queue.init(manifest)
        with self.assertRaises(ValueError):
            self.queue.init(manifest.model_copy(update={"title": "changed"}))
        duplicate = manifest.model_copy(update={"id": "other", "request_id": "other"})
        with self.assertRaises(ValueError):
            self.queue.init(duplicate)
        for deps in [["missing"], ["B"]]:
            data = manifest.model_dump()
            data["tasks"][0]["depends_on"] = deps
            with self.assertRaises(ValueError):
                Manifest.model_validate(data)
        _, attempt = self.claim("one")
        self.queue.submit(
            attempt,
            Result(status="failed", changes="", error="failed", next_step="Independent next task"),
        )
        self.assertEqual(load_state(self.path).batches[0].tasks[0].status, "failed")

    def test_secrets_are_redacted_on_disk_and_logs_rejected(self) -> None:
        samples = [
            "Authorization: Bearer abcdef123456789",
            '{"api_key":"abcdef123456789"}',
            "OPENAI_API_KEY=abcdef123456789",
            "password='abcdef123456789 with spaces'",
            "postgresql://user:abcdef123456789@localhost/db",
        ]
        for value in samples:
            with self.subTest(value=value):
                self.assertNotIn("abcdef123456789", redact(value))
                self.assertEqual(redact(redact(value)), redact(value))
        self.queue.init(self.manifest())
        _, attempt = self.claim("one")
        bad = self.success("A")
        bad.validation[0].evidence = [self.evidence("evidence/A.log", samples[1])]
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, bad)
        result = Result(status="failed", changes=samples[0], error=samples[2], next_step=samples[3])
        self.queue.submit(attempt, result)
        self.assertNotIn("abcdef123456789", self.path.read_text())

    def test_paths_symlinks_and_corrupt_state_fail_closed(self) -> None:
        self.queue.init(self.manifest())
        _, attempt = self.claim("one")
        good = self.success("A")
        bad = good.model_copy(deep=True)
        bad.validation[0].evidence[0].path = "../secret"
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, bad)
        (self.root / "outputs/A.txt").unlink()
        (self.root / "outputs/A.txt").symlink_to(self.root / "evidence/A.log")
        with self.assertRaises(ValueError):
            self.queue.submit(attempt, good)
        self.path.write_text("{")
        with self.assertRaises(ValueError):
            self.queue.claim("batch", "new", "owner")
        self.assertEqual(self.path.read_text(), "{")

    def test_read_only_missing_state_does_not_create_files(self) -> None:
        self.assertEqual(load_state(self.path).batches, [])
        self.assertFalse(self.path.exists())
        self.assertNotIn("tasks", json.loads(load_state(self.path).model_dump_json()))

    def test_concurrent_processes_only_one_claim_and_failed_write_rolls_back(self) -> None:
        self.queue.init(self.manifest())

        def claim(number: int) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "task_agent_devtools.coordination",
                    "--state",
                    str(self.path),
                    "claim",
                    "--batch",
                    "batch",
                    "--request-id",
                    f"parallel-{number}",
                    "--owner",
                    "parallel",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(claim, range(12)))
        claimed = [json.loads(result.stdout) for result in results if result.returncode == 0]
        self.assertEqual(sum(bool(result["dispatch_allowed"]) for result in claimed), 1)
        state = load_state(self.path)
        self.assertEqual(sum(len(task.attempts) for task in state.batches[0].tasks), 1)
        before = self.path.read_bytes()
        with self.assertRaises(RuntimeError), self.queue.transaction() as mutable:
            mutable.batches.clear()
            raise RuntimeError("controlled pre-commit interruption")
        self.assertEqual(self.path.read_bytes(), before)
