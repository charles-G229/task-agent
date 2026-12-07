"""Real CLI/subprocess acceptance fixture, not an Agent execution registry.

Creates only a dedicated workspace, small output files and sanitized evidence logs.
Every ledger operation starts a new Python process to exercise persistence/restart.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--batch", default="coord002-demo")
    args = parser.parse_args()
    workspace = args.directory.absolute()
    workspace.mkdir(parents=True, exist_ok=False)
    (workspace / "outputs").mkdir()
    (workspace / "evidence").mkdir()
    state_path = args.state.absolute()
    cli = [sys.executable, "-m", "task_agent_devtools.coordination", "--state", str(state_path)]
    transcript: list[dict[str, Any]] = []

    def command(*arguments: str) -> dict[str, Any]:
        completed = subprocess.run(
            cli + list(arguments), capture_output=True, text=True, check=False, timeout=30
        )
        transcript.append(
            {
                "command": list(arguments),
                "exit_code": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }
        )
        if completed.returncode:
            raise RuntimeError(f"CLI failed: {completed.stderr}")
        return dict(json.loads(completed.stdout))

    def evidence(relative: str) -> dict[str, str]:
        return {
            "path": relative,
            "sha256": hashlib.sha256((workspace / relative).read_bytes()).hexdigest(),
        }

    manifest = {
        "id": args.batch,
        "request_id": f"{args.batch}-authorization",
        "title": "COORD-002真实CLI验收",
        "authorization": "COORD-002明确授权：小任务链A→B，F受控失败两次，D阻塞，独立C继续",
        "workspace": str(workspace),
        "tasks": [
            {
                "id": key,
                "request_id": f"{args.batch}-{key}",
                "title": f"演示任务 {key}",
                "instructions": "在独立演示目录写入并验证小文本；F预期受控失败；不改产品文件",
                "depends_on": deps,
                "retry_safe": True,
                "max_attempts": 2,
                "required_artifacts": [f"outputs/{key}.txt"],
                "required_checks": ["output-check"],
                "requires_review": True,
            }
            for key, deps in [("A", []), ("B", ["A"]), ("F", []), ("D", ["F"]), ("C", [])]
        ],
    }
    manifest_path = workspace / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    assert command("init", "--manifest", str(manifest_path))["created"]
    assert not command("init", "--manifest", str(manifest_path))["created"]
    processed: list[str] = []
    replay_checked = False
    stopped = False
    for index in range(12):
        request = f"{args.batch}-claim-{index}"
        claim = command(
            "claim", "--batch", args.batch, "--request-id", request, "--owner", "COORD-002-demo"
        )
        if not claim["dispatch_allowed"]:
            assert claim["reason"] == "no_runnable"
            stopped = True
            break
        task = claim["task"]
        key = task["id"]
        attempt = claim["attempt"]["id"]
        command("bind", "--attempt", attempt, "--executor-id", f"local-subprocess:{attempt}")
        if key == "A":
            # Parallel callers must all observe the durable running attempt.
            def competing(number: int) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    cli
                    + [
                        "claim",
                        "--batch",
                        args.batch,
                        "--request-id",
                        f"competitor-{number}",
                        "--owner",
                        "competing",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )

            with ThreadPoolExecutor(max_workers=4) as pool:
                for completed in pool.map(competing, range(8)):
                    assert (
                        completed.returncode == 2
                        or not json.loads(completed.stdout)["dispatch_allowed"]
                    )
            assert not command(
                "claim", "--batch", args.batch, "--request-id", request, "--owner", "COORD-002-demo"
            )["dispatch_allowed"]
        worker_code = (
            "from pathlib import Path; import sys; key=sys.argv[1]; "
            "assert key in {'A','B','C','F'}; "
            "sys.exit(7) if key=='F' else None; "
            "assert key!='B' or Path('outputs/A.txt').read_text()=='A\\n'; "
            "p=Path('outputs')/(key+'.txt'); "
            "f=p.open('x'); f.write(key+'\\n'); f.close(); "
            "f=Path('side-effects.txt').open('a'); f.write(key+'\\n'); f.close(); "
            "print('created', key)"
        )
        worker = subprocess.run(
            [sys.executable, "-c", worker_code, key],
            cwd=workspace,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        log_path = f"evidence/{attempt}.log"
        log = f"worker exit={worker.returncode}\n{worker.stdout}{worker.stderr}"
        validation: list[dict[str, Any]] = []
        if worker.returncode == 0:
            verifier = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from pathlib import Path; import sys; key=sys.argv[1]; "
                    "assert (Path('outputs')/(key+'.txt')).read_text()==key+'\\n'; "
                    "assert Path('side-effects.txt').read_text().splitlines().count(key)==1; "
                    "print('independent content and exactly-one demo side-effect check passed')",
                    key,
                ],
                cwd=workspace,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            log += f"verifier exit={verifier.returncode}\n{verifier.stdout}{verifier.stderr}"
            assert verifier.returncode == 0
            status = "succeeded"
            error = ""
        else:
            assert key == "F" and worker.returncode == 7
            status = "failed"
            error = "Controlled fixture exits 7; expected failure retained, maximum two attempts"
        (workspace / log_path).write_text(log)
        validation.append(
            {
                "name": "output-check",
                "status": "passed" if status == "succeeded" else "failed",
                "exit_code": 0 if status == "succeeded" else worker.returncode,
                "evidence": [evidence(log_path)],
            }
        )
        result = {
            "status": status,
            "changes": f"Real subprocess {key}, attempt {task['attempts'][-1]['number']}",
            "validation": validation,
            "artifacts": [evidence(f"outputs/{key}.txt")] if status == "succeeded" else [],
            "error": error,
            "next_step": "Continue authorized dependency-ready tasks; user acceptance separate",
        }
        result_path = workspace / f"result-{attempt}.json"
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        if key == "A":
            # The worker exited after its side effect; a fresh CLI must not redispatch.
            resumed = command(
                "claim",
                "--batch",
                args.batch,
                "--request-id",
                "after-worker-exit",
                "--owner",
                "restarted-coordinator",
            )
            assert resumed["reason"] == "running"
            assert (workspace / "side-effects.txt").read_text() == "A\n"
            replay_checked = True
        assert command("submit", "--attempt", attempt, "--result", str(result_path))["recorded"]
        assert not command("submit", "--attempt", attempt, "--result", str(result_path))["recorded"]
        processed.append(key)
    assert stopped and replay_checked
    assert processed == ["A", "B", "F", "F", "C"]
    state = command("status")
    batch = next(batch for batch in state["batches"] if batch["id"] == args.batch)
    statuses = {task["id"]: task["status"] for task in batch["tasks"]}
    assert statuses == {
        "A": "succeeded",
        "B": "succeeded",
        "F": "failed",
        "D": "blocked",
        "C": "succeeded",
    }
    assert (workspace / "side-effects.txt").read_text().splitlines() == ["A", "B", "C"]
    assert all(task["user_acceptance"] == "pending" for task in batch["tasks"])
    final = command(
        "claim", "--batch", args.batch, "--request-id", "after-final-restart", "--owner", "restart"
    )
    assert final["reason"] == "no_runnable"
    report = {
        "batch": args.batch,
        "state": str(state_path),
        "processed": processed,
        "statuses": statuses,
        "side_effects": ["A", "B", "C"],
        "restart_replay_checked": replay_checked,
        "concurrent_claim_checked": True,
        "stopped_without_runnable": stopped,
        "semantic_verification": "Independent content and side-effect count checks passed",
        "user_acceptance": "pending",
        "pid": os.getpid(),
    }
    (workspace / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (workspace / "cli-transcript.json").write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2)
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
