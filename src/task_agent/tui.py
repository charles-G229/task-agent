"""Launch the repository-local terminal frontend with this Python environment."""

import os
import shutil
import sys
from pathlib import Path

from .paths import checkout_root


class TuiLaunchError(RuntimeError):
    """Actionable local frontend installation error."""


def launch_tui(
    workspace: Path,
    *,
    thread_id: str | None,
    continue_session: bool,
    trace_dir: Path,
    recursion_limit: int,
    demo: bool,
) -> int:
    root = checkout_root()
    if root is None:
        raise TuiLaunchError("TUI 需要源码目录，请在项目根目录执行 pip install -e . 后启动")
    frontend = root / "apps" / "tui"
    local_bun = root / ".tools" / "bun" / "bin" / "bun"
    bun = shutil.which("bun")
    if bun is None and local_bun.is_file() and os.access(local_bun, os.X_OK):
        bun = str(local_bun)
    if bun is None:
        raise TuiLaunchError("未找到 Bun，请按 README 的 TUI 安装步骤配置运行时")
    if not (frontend / "node_modules" / "@opentui" / "solid").is_dir():
        raise TuiLaunchError(
            "TUI 依赖尚未安装，请在 apps/tui 目录执行 bun install --frozen-lockfile"
        )
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise TuiLaunchError("TUI 需要交互式终端，请在终端中运行 task-agent tui")
    arguments = [
        bun,
        "run",
        "--cwd",
        str(frontend),
        "src/index.tsx",
        "--workspace",
        str(workspace.resolve()),
        "--trace-dir",
        str(trace_dir.resolve()),
        "--recursion-limit",
        str(recursion_limit),
    ]
    if thread_id is not None:
        arguments.extend(["--thread-id", thread_id])
    if continue_session:
        arguments.append("--continue")
    if demo:
        arguments.append("--demo")
    environment = dict(os.environ)
    environment["TASK_AGENT_PYTHON"] = sys.executable
    # Replace the launcher so terminal signals reach the frontend directly.
    os.execve(bun, arguments, environment)
    return 0
