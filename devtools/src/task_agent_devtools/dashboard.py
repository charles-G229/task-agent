"""Read-only, loopback project dashboard; deliberately independent of Agent execution."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from task_agent_devtools.coordination import load_state
from task_agent_devtools.handoffs import load_handoffs
from task_agent_devtools.paths import checkout_root

DOCUMENTS = frozenset(
    {
        "README.md",
        "docs/PLAN.md",
        "docs/PROGRESS.md",
        "docs/WORKFLOW.md",
        "docs/CODING_STANDARDS.md",
        "docs/TUI.md",
        "docs/TASKS.md",
        "docs/DASHBOARD.md",
        "docs/ROADMAP_AUDIT.md",
        "docs/deliveries/dashboard-v1.md",
        "docs/deliveries/dashboard-redesign.md",
    }
)
MAX_BYTES = 2 * 1024 * 1024


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Goal(Record):
    title: str
    summary: str
    milestone: str
    criteria: list[str]
    next_steps: list[str]


class Task(Record):
    id: str
    title: str
    status: Literal["待开始", "进行中", "阻塞", "待验收", "已完成"]
    goal: str
    scope: str
    acceptance: list[str]
    owner: str
    conversation_id: str | None
    dependencies: str
    location: str
    updated_at: str
    source: str
    result: str
    remaining: list[str]
    engineering: str
    learning: str
    user_action: str = ""
    deferred_reason: str = ""
    milestone: str = "未归类"
    planning: Literal["近期", "后续", "候选"] = "近期"
    implementation: str = "待核对"
    validation: str = "待核对"
    experience: str = "待核对"
    source_refs: list[str] = Field(default_factory=list)


class Daily(Record):
    date: str
    category: str
    title: str
    summary: str
    source: str


class Conversation(Record):
    source: str
    role: str
    title: str
    id: str | None
    status: str
    checked_at: str
    summary: str


class Artifact(Record):
    title: str
    path: str
    summary: str


class Learning(Record):
    stage: Literal["已建立基线", "当前停留", "后续主题", "待归类"] = "待归类"
    engineering: str = "待核对"
    topic: str = ""
    curriculum: list[str] = Field(default_factory=list)
    next_step: str = ""
    checked_at: str = ""
    source_refs: list[str] = Field(default_factory=list)
    implementation: str = "待核对"
    validation: str = "待核对"
    experience: str = "待核对"
    title: str
    status: str
    summary: str
    source: str


class Project(Record):
    schema_version: Literal[1]
    updated_at: str
    source: str
    goal: Goal
    product_goal: Goal | None = None
    tasks: list[Task]
    daily: list[Daily]
    conversations: list[Conversation]
    artifacts: list[Artifact]
    learning: list[Learning]


def read_text(root: Path, relative: str) -> str:
    """Read bounded text, rejecting symlinks even inside the checkout."""
    path = root / relative
    if any(part.is_symlink() for part in [path, *path.parents] if part != root.parent):
        raise ValueError("symbolic link")
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("not a regular checkout file")
    with path.open("rb") as handle:
        content = handle.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("file too large")
    return content.decode("utf-8")


def load_project(root: Path) -> Project:
    project = Project.model_validate_json(read_text(root, "project/records.json"))
    ids = [task.id for task in project.tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task ids")
    return project


def make_handler(
    root: Path, coordination_state: Path | None = None
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            # Request URLs can contain arbitrary text; keep them out of logs.
            pass

        def respond(self, status: int, body: bytes, mime: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; script-src 'self'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def json_response(self, status: int, data: object) -> None:
            self.respond(
                status,
                json.dumps(data, ensure_ascii=False).encode(),
                "application/json; charset=utf-8",
            )

        def do_GET(self) -> None:
            host = self.headers.get("Host", "")
            port = self.server.server_port  # type: ignore[attr-defined]
            if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.json_response(403, {"error": "仅接受本机地址访问。"})
                return
            url = urlsplit(self.path)
            try:
                if url.path == "/api/project":
                    self.json_response(200, load_project(root).model_dump())
                elif url.path == "/api/coordination":
                    state_path = coordination_state or root / "runs/coordination/state.json"
                    self.json_response(200, load_state(state_path).model_dump())
                elif url.path == "/api/handoffs":
                    queue_path = coordination_state or root / "runs/coordination/state.json"
                    self.json_response(
                        200, load_handoffs(queue_path.with_name("handoffs.json")).model_dump()
                    )
                elif url.path == "/api/document":
                    path = parse_qs(url.query).get("path", [""])[0]
                    if path not in DOCUMENTS:
                        self.json_response(404, {"error": "此来源未开放网页预览，请在仓库中核对。"})
                        return
                    self.json_response(200, {"path": path, "content": read_text(root, path)})
                else:
                    assets = {
                        "/": ("index.html", "text/html"),
                        "/index.html": ("index.html", "text/html"),
                        "/app.js": ("app.js", "text/javascript"),
                        "/model.mjs": ("model.mjs", "text/javascript"),
                        "/styles.css": ("styles.css", "text/css"),
                    }
                    if url.path not in assets:
                        self.json_response(404, {"error": "页面不存在。"})
                        return
                    name, mime = assets[url.path]
                    self.respond(
                        200,
                        read_text(root, f"apps/dashboard/{name}").encode(),
                        f"{mime}; charset=utf-8",
                    )
            except (OSError, ValueError, ValidationError):
                self.json_response(
                    503, {"error": "项目记录或来源文件不可用，请检查文件格式与路径后重试。"}
                )

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="本地项目看板（只读，无模型或数据库要求）")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--check", action="store_true", help="校验持久化项目记录后退出")
    parser.add_argument("--coordination-state", type=Path, help="开发协作运行记录路径（只读）")
    args = parser.parse_args()
    root = checkout_root()
    if root is None:
        parser.error("请在源码 checkout 中使用 editable 安装运行看板")
    assert root is not None
    if args.check:
        try:
            load_project(root)
        except (OSError, ValueError):
            parser.exit(1, "项目记录校验失败，请检查 project/records.json。\n")
        print("项目记录校验通过。")
        return 0
    if not 0 <= args.port <= 65535:
        parser.error("端口必须在 0–65535 之间")
    try:
        with ThreadingHTTPServer(
            ("127.0.0.1", args.port), make_handler(root, args.coordination_state)
        ) as server:
            print(f"项目看板 http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except OSError:
        parser.exit(1, "无法启动本地看板，请检查端口是否已占用。\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
