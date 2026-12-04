"""Versioned local JSONL transport for the terminal client.

One supervised thread runs the existing synchronous graph. Cancellation closes
its stream at the next event and waits for in-flight work and persistence cleanup.
"""

import json
import stat
import sys
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any, TextIO, cast
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from .approval import ApprovalDecision, ApprovalError, pending_approval
from .config import create_model
from .graph import build_graph
from .persistence import PersistenceError, open_postgres, session_title
from .runner import RunCancelled
from .session import ChatSession, SessionError, has_pending_turn
from .tools import build_tools
from .workspace import Workspace, WorkspaceError

MAX_LINE_BYTES = 2 * 1024 * 1024
MAX_PREVIEW = 16000


class ProtocolError(ValueError):
    pass


def string(params: dict[str, Any], name: str, limit: int = 8192) -> str:
    value = params.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise ProtocolError(f"{name} 必须为 1 至 {limit} 个字符的非空文本")
    return value


def thread_identifier(params: dict[str, Any]) -> str:
    value = string(params, "thread_id", 128)
    if any(character.isspace() for character in value):
        raise ProtocolError("thread_id 不得包含空白")
    return value


def integer(params: dict[str, Any], name: str, default: int, low: int, high: int) -> int:
    value = params.get(name, default)
    if type(value) is not int or not low <= value <= high:
        raise ProtocolError(f"{name} 必须为 {low} 至 {high} 的整数")
    return int(value)


def message_view(message: BaseMessage) -> dict[str, object]:
    """Bound display data while full framework messages remain in checkpoint/trace."""
    result: dict[str, object] = {
        "id": message.id,
        "role": {"human": "user", "ai": "assistant", "tool": "tool"}.get(
            message.type, message.type
        ),
        "text": message.text[:MAX_PREVIEW],
        "truncated": len(message.text) > MAX_PREVIEW,
    }
    if isinstance(message, AIMessage):
        calls: list[dict[str, object]] = []
        for call in message.tool_calls:
            args = dict(call["args"])
            # File-write content is the only potentially large argument in current tools.
            for key, value in args.items():
                if isinstance(value, str) and len(value) > MAX_PREVIEW:
                    args[key] = value[:MAX_PREVIEW] + "\n[显示已截断，完整参数见执行记录]"
                    result["truncated"] = True
            calls.append({"id": call["id"], "name": call["name"], "args": args})
        result["tool_calls"] = calls
    if isinstance(message, ToolMessage):
        result.update(tool_call_id=message.tool_call_id, name=message.name, status=message.status)
    return result


@dataclass
class ActiveTurn:
    run_id: str
    request_id: str
    cancel: Event = field(default_factory=Event)
    thread: Thread | None = None
    trace_path: str | None = None


class Bridge:
    def __init__(self, output: TextIO, session: ChatSession | None = None) -> None:
        self.output = output
        self.session = session
        self.resources = ExitStack()
        self.output_lock = Lock()
        self.transport_closed = Event()
        self.active_lock = Lock()
        self.active: ActiveTurn | None = None
        self.stopping = False

    def write(self, payload: dict[str, object]) -> None:
        if self.transport_closed.is_set():
            return
        line = json.dumps({"version": 1, **payload}, ensure_ascii=False)
        if len(line.encode("utf-8")) > MAX_LINE_BYTES:
            raise ProtocolError("输出超过协议大小限制，请查看原始执行记录")
        with self.output_lock:
            try:
                self.output.write(line + "\n")
                self.output.flush()
            except BrokenPipeError:
                self.transport_closed.set()
                raise

    def event(self, name: str, data: dict[str, object], turn: ActiveTurn | None = None) -> None:
        payload: dict[str, object] = {"type": "event", "event": name, "data": data}
        if self.session is not None:
            payload["thread_id"] = self.session.thread_id
        if turn is not None:
            payload.update(request_id=turn.request_id, run_id=turn.run_id)
        self.write(payload)

    def response(self, request_id: str, result: dict[str, object]) -> None:
        self.write({"type": "response", "request_id": request_id, "ok": True, "result": result})

    def error(self, request_id: str, code: str, message: str) -> None:
        self.write(
            {
                "type": "response",
                "request_id": request_id,
                "ok": False,
                "error": {"code": code, "message": message},
            }
        )

    def require_session(self) -> ChatSession:
        if self.session is None:
            raise ProtocolError("请先 initialize")
        return self.session

    def state(self) -> dict[str, object]:
        session = self.require_session()
        with session.lock(session.thread_id):
            snapshot = session.snapshot()
        messages = [
            item
            for item in snapshot.values.get("messages", [])
            if item.type in {"human", "ai", "tool"}
        ]
        views: list[dict[str, object]] = []
        size = 0
        for message in reversed(messages[-20:]):
            view = message_view(message)
            size += len(json.dumps(view, ensure_ascii=False).encode("utf-8"))
            if size > MAX_LINE_BYTES // 2:
                break
            views.insert(0, view)
        return {
            "thread_id": session.thread_id,
            "title": session_title(snapshot.values) if messages else "新会话",
            "workspace": str(session.workspace_root),
            "model": session.model_name,
            "pending": has_pending_turn(snapshot),
            "approval": pending_approval(snapshot),
            "messages": views,
            "truncated": len(messages) > len(views),
        }

    def initialize(self, params: dict[str, Any]) -> dict[str, object]:
        if self.session is not None:
            raise ProtocolError("当前进程已经初始化")
        workspace = Workspace(Path(string(params, "workspace")))
        trace_dir = Path(params.get("trace_dir", "runs")).resolve()
        recursion_limit = integer(params, "recursion_limit", 16, 1, 1000)
        thread_id = thread_identifier(params) if "thread_id" in params else str(uuid4())
        continuation = params.get("continue_session", False)
        if type(continuation) is not bool or (continuation and "thread_id" in params):
            raise ProtocolError("continue_session 必须为布尔值，且与 thread_id 互斥")
        with ExitStack() as pending:
            model = create_model()
            persistence = pending.enter_context(open_postgres())
            if continuation:
                sessions = persistence.list_sessions(workspace.root, 1, 0)
                if not sessions:
                    raise SessionError("当前 Workspace 没有历史会话，请新建会话")
                thread_id = sessions[0].thread_id
            self.session = ChatSession(
                graph=build_graph(
                    model,
                    build_tools(workspace),
                    checkpointer=persistence.saver,
                    approval_required=True,
                ),
                workspace_root=workspace.root,
                trace_dir=trace_dir,
                recursion_limit=recursion_limit,
                model_name=model.model_name,
                thread_id=thread_id,
                lock=persistence.lock,
                list_sessions=persistence.list_sessions,
                approval_required=True,
            )
            try:
                result = self.state()
            except BaseException:
                self.session = None
                raise
            self.resources.enter_context(pending.pop_all())
        return result

    def observe(self, turn: ActiveTurn, name: str, data: dict[str, object]) -> None:
        if name == "turn.started":
            turn.trace_path = str(data["trace_path"])
            self.event(name, data, turn)
            self.event("phase", {"name": "model"}, turn)
            return
        if name == "tools.started":
            for call in cast(list[dict[str, object]], data["calls"]):
                self.event(
                    "tool.started",
                    {"tool_call_id": call["id"], "name": call["name"], "args": call["args"]},
                    turn,
                )
            self.event("phase", {"name": "tools"}, turn)
            return
        if name != "node.message":
            self.event(name, data, turn)
            return
        message = data["message"]
        if not isinstance(message, BaseMessage):
            raise TypeError("Invalid runner message")
        self.event("message", {"message": message_view(message)}, turn)
        if isinstance(message, AIMessage):
            for call in cast(list[dict[str, object]], message_view(message)["tool_calls"]):
                self.event(
                    "tool.proposed",
                    {"tool_call_id": call["id"], "name": call["name"], "args": call["args"]},
                    turn,
                )
            if message.tool_calls:
                self.event("phase", {"name": "approval_gate"}, turn)
        if isinstance(message, ToolMessage):
            self.event(
                "tool.finished",
                {
                    "tool_call_id": message.tool_call_id,
                    "name": message.name,
                    "status": message.status,
                    "result": message.text[:MAX_PREVIEW],
                },
                turn,
            )
            if message.name == "write_file" and message.status == "success":
                try:
                    result = json.loads(message.text)
                    path = result.get("path") if isinstance(result, dict) else None
                    if isinstance(path, str):
                        self.event("artifact", {"path": path}, turn)
                except ValueError:
                    pass
            self.event("phase", {"name": "model"}, turn)

    def execute(
        self, turn: ActiveTurn, text: str | None, decision: ApprovalDecision | None = None
    ) -> None:
        # start holds this lock until the accepted response has been flushed.
        with self.active_lock:
            pass
        session = self.require_session()
        started = monotonic()
        status = "completed"
        error: dict[str, object] = {}
        try:
            if turn.cancel.is_set():
                raise RunCancelled()

            def observer(name: str, data: dict[str, object]) -> None:
                self.observe(turn, name, data)

            if decision is not None:
                session.approve(decision, observer=observer, cancel=turn.cancel)
            elif text is None:
                session.retry(observer=observer, cancel=turn.cancel)
            else:
                self.event("message", {"message": {"role": "user", "text": text}}, turn)
                session.turn(text, observer=observer, cancel=turn.cancel)
        except RunCancelled:
            status = "cancelled"
        except GraphRecursionError:
            status = "recursion_limit"
            error = {"code": "recursion_limit", "message": "已达到图执行步数上限"}
        except Exception as exc:
            status = "error"
            error = {"code": type(exc).__name__, "message": safe_error(exc)}
        finally:
            # session.turn/retry has exited its lock, and stream.close has joined workers.
            try:
                with session.lock(session.thread_id):
                    snapshot = session.snapshot()
                    pending: bool | None = has_pending_turn(snapshot)
                    approval = pending_approval(snapshot)
                    if approval is not None and status == "completed":
                        status = "waiting_approval"
            except Exception:
                pending = None
                approval = None
            data: dict[str, object] = {
                "status": status,
                "trace_path": turn.trace_path,
                "elapsed_ms": round((monotonic() - started) * 1000),
                "pending": pending,
                "approval": approval,
            }
            if error:
                data["error"] = error
            with self.active_lock:
                try:
                    self.event("turn.finished", data, turn)
                except BrokenPipeError:
                    pass
                finally:
                    self.active = None

    def start(
        self, request_id: str, text: str | None, decision: ApprovalDecision | None = None
    ) -> None:
        self.require_session()
        turn = ActiveTurn(str(uuid4()), request_id)
        turn.thread = Thread(target=self.execute, args=(turn, text, decision), name="agent-turn")
        with self.active_lock:
            self.active = turn
            try:
                turn.thread.start()
            except BaseException:
                self.active = None
                raise
            try:
                self.response(request_id, {"accepted": True, "run_id": turn.run_id})
            except BaseException:
                turn.cancel.set()
                raise

    def cancel(self, request_id: str, params: dict[str, Any]) -> None:
        run_id = string(params, "run_id", 128)
        with self.active_lock:
            turn = self.active
            if turn is None or turn.run_id != run_id:
                raise ProtocolError("该运行已结束或 run_id 不匹配")
            turn.cancel.set()
            self.response(request_id, {"accepted": True, "run_id": run_id})
            self.event("phase", {"name": "cancelling"}, turn)

    def close(self) -> None:
        self.stopping = True
        with self.active_lock:
            turn = self.active
            if turn is not None:
                turn.cancel.set()
        if turn is not None and turn.thread is not None:
            turn.thread.join()
        self.resources.close()

    def dispatch(self, method: str, params: dict[str, Any]) -> dict[str, object]:
        if method == "initialize":
            if "trace_dir" in params:
                string(params, "trace_dir")
            return self.initialize(params)
        session = self.require_session()
        if method == "session.state":
            return self.state()
        if method == "session.new":
            previous_id = session.thread_id
            session.thread_id = str(uuid4())
            try:
                return self.state()
            except BaseException:
                session.thread_id = previous_id
                raise
        if method == "session.resume":
            thread_id = thread_identifier(params)
            with session.lock(thread_id):
                snapshot = session.snapshot(thread_id)
                if not snapshot.created_at:
                    raise SessionError("所选会话已不存在")
            previous_id = session.thread_id
            session.thread_id = thread_id
            try:
                return self.state()
            except BaseException:
                session.thread_id = previous_id
                raise
        if method == "sessions.list":
            offset = integer(params, "offset", 0, 0, 100000)
            limit = integer(params, "limit", 20, 1, 100)
            sessions = session.list_sessions(session.workspace_root, limit + 1, offset)
            return {
                "sessions": [
                    {
                        "thread_id": item.thread_id,
                        "title": item.title,
                        "updated_at": item.updated_at.isoformat(),
                    }
                    for item in sessions[:limit]
                ],
                "has_more": len(sessions) > limit,
                "offset": offset,
            }
        if method == "file.read":
            result = Workspace(session.workspace_root).read_file(
                string(params, "path"),
                integer(params, "offset", 0, 0, 1024 * 1024),
                integer(params, "limit", MAX_PREVIEW, 1, MAX_PREVIEW),
            )
            return {**result, "truncated": not result["eof"]}
        if method == "trace.read":
            root = session.trace_dir.resolve()
            path = Path(string(params, "path"))
            if not path.is_absolute():
                path = root / path
            path = path.resolve(strict=True)
            if not path.is_relative_to(root) or path.suffix != ".jsonl":
                raise ProtocolError("只能查看当前执行记录目录中的 JSONL 文件")
            if not stat.S_ISREG(path.stat().st_mode):
                raise ProtocolError("执行记录必须为普通文件")
            with path.open(encoding="utf-8") as stream:
                content = stream.read(256001)
            return {
                "path": str(path),
                "content": content[:256000],
                "truncated": len(content) > 256000,
            }
        raise ProtocolError("未知 method")

    def handle(self, request: object) -> None:
        request_id = ""
        try:
            if not isinstance(request, dict):
                raise ProtocolError("请求必须为 JSON 对象")
            request_id = string(request, "request_id", 128)
            if type(request.get("version")) is not int or request["version"] != 1:
                raise ProtocolError("协议 version 必须为 1")
            method = string(request, "method", 128)
            params = request.get("params", {})
            if not isinstance(params, dict):
                raise ProtocolError("params 必须为 JSON 对象")
            if method == "shutdown":
                self.close()
                self.response(request_id, {"stopped": True})
                return
            if method == "turn.cancel":
                self.cancel(request_id, params)
                return
            with self.active_lock:
                busy = self.active is not None
            if busy:
                self.error(request_id, "busy", "正在执行，请等待完成或取消当前运行")
                return
            if method == "approval.respond":
                if type(params.get("approved")) is not bool:
                    raise ProtocolError("approved 必须为布尔值")
                decision: ApprovalDecision = {
                    "thread_id": thread_identifier(params),
                    "interrupt_id": string(params, "interrupt_id", 128),
                    "batch_id": string(params, "batch_id", 128),
                    "approved": params["approved"],
                }
                if decision["thread_id"] != self.require_session().thread_id:
                    raise ProtocolError("确认不属于当前会话")
                self.start(request_id, None, decision)
                return
            if method in {"turn.start", "turn.retry"}:
                text = string(params, "text", 32000) if method == "turn.start" else None
                self.start(request_id, text)
                return
            self.response(request_id, self.dispatch(method, params))
        except Exception as exc:
            self.error(request_id, type(exc).__name__, safe_error(exc))


def safe_error(exc: Exception) -> str:
    if isinstance(
        exc, (ProtocolError, SessionError, PersistenceError, WorkspaceError, ApprovalError)
    ):
        return str(exc)
    return f"操作失败（{type(exc).__name__}），请检查配置或执行记录"


def serve(source: TextIO, output: TextIO) -> int:
    bridge = Bridge(output)
    try:
        bridge.event("ready", {"protocol_version": 1})
        while not bridge.stopping:
            line = source.readline(MAX_LINE_BYTES + 1)
            if not line:
                break
            if len(line.encode("utf-8")) > MAX_LINE_BYTES or not line.endswith("\n"):
                bridge.event("fatal", {"code": "invalid_frame", "message": "请求过长或缺少换行"})
                return 1
            try:
                request = json.loads(line)
            except (ValueError, RecursionError):
                bridge.error("", "invalid_json", "请求必须为有效 JSON")
                continue
            bridge.handle(request)
        return 0
    except (BrokenPipeError, KeyboardInterrupt):
        return 130
    finally:
        bridge.close()


def main() -> int:
    # Reserve stdout exclusively for the protocol, including third-party diagnostics.
    output = sys.stdout
    sys.stdout = sys.stderr
    return serve(sys.stdin, output)


if __name__ == "__main__":
    raise SystemExit(main())
