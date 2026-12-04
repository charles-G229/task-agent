from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, StateSnapshot

from .approval import ApprovalDecision, pending_approval, validate_response
from .graph import AgentGraph, AgentState, initial_state
from .persistence import PersistenceError, SessionInfo, session_title
from .runner import RunObserver, run_graph


class RunControls(TypedDict, total=False):
    observer: RunObserver | None
    cancel: Event | None


class SessionError(ValueError):
    """可直接展示给用户的会话操作错误。"""


def has_pending_turn(snapshot: StateSnapshot) -> bool:
    """包括已保存节点写入、尚未推进到下一节点的轮次。"""
    if snapshot.next:
        return True
    messages = snapshot.values.get("messages", [])
    if not messages:
        return False
    last = messages[-1]
    return not isinstance(last, AIMessage) or bool(last.tool_calls)


@dataclass
class ChatSession:
    graph: AgentGraph
    workspace_root: Path
    trace_dir: Path
    recursion_limit: int
    model_name: str
    thread_id: str
    lock: Callable[[str], AbstractContextManager[None]]
    list_sessions: Callable[[Path, int, int], list[SessionInfo]]
    approval_required: bool = False

    def config(self, thread_id: str | None = None) -> RunnableConfig:
        return {"configurable": {"thread_id": thread_id or self.thread_id}}

    def snapshot(self, thread_id: str | None = None) -> StateSnapshot:
        snapshot = self.graph.get_state(self.config(thread_id))
        if snapshot.values or snapshot.created_at:
            # 首次输入已持久化、START 尚未应用时，从 checkpoint 元数据核对绑定。
            saved_root = snapshot.values.get("workspace_root") or (snapshot.metadata or {}).get(
                "workspace_root"
            )
            if saved_root is None:
                raise SessionError("已有会话缺少 Workspace 绑定，请使用新的 thread_id")
            if saved_root != str(self.workspace_root):
                raise SessionError("该会话已绑定其他 Workspace，请使用原目录或新的 thread_id")
        return snapshot

    def validate(self) -> None:
        with self.lock(self.thread_id):
            snapshot = self.snapshot()
        if snapshot.created_at:
            self.show_restored(snapshot)

    def show_restored(self, snapshot: StateSnapshot) -> None:
        print(f"已恢复会话 {session_title(snapshot.values)}")
        print(f"会话 ID {self.thread_id}")
        labels = {"human": "你", "ai": "助手", "tool": "工具"}
        messages = snapshot.values.get("messages", [])
        for message in messages[-6:]:
            if message.type in labels and message.text:
                preview = " ".join(message.text.split())[:240]
                print(f"  {labels[message.type]}  {preview}")
        if pending_approval(snapshot):
            print("此会话等待工具确认，请在 TUI 中打开该会话批准或拒绝。")
        elif has_pending_turn(snapshot):
            print("上轮执行尚未完成。输入 /retry 接续，或 /new 开始新会话。")

    def resume(self, thread_id: str) -> None:
        """验证成功后切换，失败时保留当前会话。"""
        with self.lock(thread_id):
            snapshot = self.snapshot(thread_id)
            if not snapshot.created_at:
                raise SessionError("所选会话已不存在，请重新打开 /sessions")
            self.thread_id = thread_id
        self.show_restored(snapshot)

    def choose_session(self) -> None:
        page_size = 20
        offset = 0
        while True:
            sessions = self.list_sessions(self.workspace_root, page_size + 1, offset)
            if not sessions:
                print("当前 Workspace 暂无历史会话，发送问题后会自动保存。")
                return
            page = sessions[:page_size]
            print(f"历史会话，第 {offset // page_size + 1} 页（本地时间）")
            for number, session in enumerate(page, 1):
                current = " [当前]" if session.thread_id == self.thread_id else ""
                updated = session.updated_at.astimezone().strftime("%Y-%m-%d %H:%M")
                print(f"{number:>2}  {session.title}  {updated}{current}")
            choice = input("输入编号恢复，n 下一页，p 上一页，回车返回> ").strip()
            if not choice:
                return
            if choice == "n" and len(sessions) > page_size:
                offset += page_size
            elif choice == "p" and offset:
                offset -= page_size
            elif (
                len(choice) <= 2
                and choice.isascii()
                and choice.isdecimal()
                and 1 <= int(choice) <= len(page)
            ):
                self.resume(page[int(choice) - 1].thread_id)
                return
            else:
                print("请输入当前页有效编号或可用的翻页命令。")

    def turn(
        self, question: str, *, observer: RunObserver | None = None, cancel: Event | None = None
    ) -> Path:
        controls: RunControls = {}
        if observer is not None or cancel is not None:
            controls = {"observer": observer, "cancel": cancel}
        with self.lock(self.thread_id):
            snapshot = self.snapshot()
            if pending_approval(snapshot):
                raise SessionError("请先在 TUI 中批准或拒绝待确认操作")
            if has_pending_turn(snapshot):
                raise SessionError("上轮执行尚未完成，请先输入 /retry 或 /new")
            state: AgentState
            if snapshot.values:
                state = {"messages": [HumanMessage(content=question)]}
            else:
                state = initial_state(question, self.workspace_root)
            state["approval_required"] = self.approval_required or snapshot.values.get(
                "approval_required", False
            )
            return run_graph(
                self.graph,
                state,
                self.trace_dir,
                self.recursion_limit,
                self.model_name,
                thread_id=self.thread_id,
                **controls,
            )

    def retry(self, *, observer: RunObserver | None = None, cancel: Event | None = None) -> Path:
        controls: RunControls = {}
        if observer is not None or cancel is not None:
            controls = {"observer": observer, "cancel": cancel}
        with self.lock(self.thread_id):
            snapshot = self.snapshot()
            if pending_approval(snapshot):
                raise SessionError("等待工具确认，不能使用 /retry；请在 TUI 中批准或拒绝")
            if (
                self.approval_required
                and has_pending_turn(snapshot)
                and not snapshot.values.get("approval_required")
            ):
                raise SessionError(
                    "旧会话的未完成执行缺少工具确认记录，无法安全接续；请新建会话重新提出任务"
                )
            if not has_pending_turn(snapshot):
                raise SessionError("当前会话没有待接续的执行")
            if "tools" in snapshot.next:
                messages = snapshot.values.get("messages", [])
                last = messages[-1] if messages else None
                safe_reads = {"list_files", "read_file", "search_files"}
                if not isinstance(last, AIMessage) or any(
                    call["name"] not in safe_reads for call in last.tool_calls
                ):
                    raise SessionError(
                        "未完成工具批次可能已产生副作用，无法确认写入结果；拒绝自动重放。"
                        "请核对 outputs 产物和执行记录，再用 /new 明确后续任务"
                    )
            return run_graph(
                self.graph,
                None,
                self.trace_dir,
                self.recursion_limit,
                self.model_name,
                thread_id=self.thread_id,
                **controls,
            )

    def approve(
        self,
        decision: ApprovalDecision,
        *,
        observer: RunObserver | None = None,
        cancel: Event | None = None,
    ) -> Path:
        with self.lock(self.thread_id):
            snapshot = self.snapshot()
            request = pending_approval(snapshot)
            if request is None:
                raise SessionError("当前会话没有待确认操作")
            if decision["interrupt_id"] != request["interrupt_id"]:
                raise SessionError("该确认已过期，请重新查看当前待确认操作")
            validate_response(decision, request)
            return run_graph(
                self.graph,
                Command(resume=decision),
                self.trace_dir,
                self.recursion_limit,
                self.model_name,
                thread_id=self.thread_id,
                observer=observer,
                cancel=cancel,
            )

    def new_thread(self) -> None:
        self.thread_id = str(uuid4())
        print(f"新会话 {self.thread_id}")

    def show_state(self) -> None:
        with self.lock(self.thread_id):
            snapshot = self.snapshot()
        messages = snapshot.values.get("messages", [])
        print(f"会话 {self.thread_id}")
        print(f"Workspace {self.workspace_root}")
        print(f"消息数 {len(messages)}，待执行节点 {', '.join(snapshot.next) or '无'}")
        print(f"轮次待接续 {has_pending_turn(snapshot)}")
        for message in messages[-6:]:
            preview = str(message.text).replace("\n", " ")[:160]
            print(f"  {message.type}  {preview}")

    def show_history(self) -> None:
        with self.lock(self.thread_id):
            self.snapshot()
            history = list(self.graph.get_state_history(self.config(), limit=5))
        if not history:
            print("当前会话尚无 checkpoint")
        for snapshot in history:
            configurable = snapshot.config.get("configurable", {})
            checkpoint_id = configurable.get("checkpoint_id", "")
            count = len(snapshot.values.get("messages", []))
            print(f"{snapshot.created_at}  {checkpoint_id}  消息数 {count}")


HELP = (
    "/new 新建会话  /sessions 历史会话  /state 查看状态\n"
    "/history 最近 5 个 checkpoint\n"
    "/retry 接续未完成执行  /help 帮助  /exit 退出\n"
    "接续可能重新执行尚未保存结果的工具，请先核对执行记录和已有产物。"
)


def run_chat(session: ChatSession) -> int:
    print(f"会话 {session.thread_id}")
    print("直接输入问题开始对话，/sessions 选择历史，启动时 --continue 接续最近会话。")
    session.validate()
    print(HELP)
    while True:
        try:
            text = input("你> ").strip()
            if not text:
                continue
            match text:
                case "/exit":
                    return 0
                case "/new":
                    session.new_thread()
                case "/state":
                    session.show_state()
                case "/history":
                    session.show_history()
                case "/sessions":
                    session.choose_session()
                case "/retry":
                    session.retry()
                case "/help":
                    print(HELP)
                case _:
                    if text.startswith("/"):
                        raise SessionError("未知命令，输入 /help 查看可用命令")
                    session.turn(text)
        except EOFError:
            print()
            return 0
        except (SessionError, PersistenceError) as exc:
            print(str(exc))
