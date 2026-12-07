"""共同的会话初始化入口；上下文存续期间持有 PostgreSQL 连接。"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .config import create_model
from .graph import build_graph
from .persistence import open_postgres
from .session import ChatSession, SessionError
from .tools import build_tools
from .workspace import Workspace


@contextmanager
def open_chat_session(
    workspace: Workspace,
    *,
    trace_dir: Path,
    recursion_limit: int,
    approval_required: bool,
    thread_id: str | None = None,
    continue_session: bool = False,
) -> Iterator[ChatSession]:
    """组装模型、持久化图和会话；退出或初始化失败时释放连接。

    调用方负责输入校验、展示和交互循环，并将上下文保持到会话使用结束。
    图和会话共用同一个审批开关，避免入口各自组装时产生差异。
    """
    if continue_session and thread_id is not None:
        raise SessionError("continue_session 与 thread_id 互斥")
    model = create_model()
    with open_postgres() as persistence:
        selected_thread = thread_id or str(uuid4())
        if continue_session:
            sessions = persistence.list_sessions(workspace.root, 1, 0)
            if not sessions:
                raise SessionError("当前 Workspace 没有历史会话，去掉 --continue 开始新对话")
            selected_thread = sessions[0].thread_id
        graph = build_graph(
            model,
            build_tools(workspace),
            checkpointer=persistence.saver,
            approval_required=approval_required,
        )
        yield ChatSession(
            graph=graph,
            workspace_root=workspace.root,
            trace_dir=trace_dir,
            recursion_limit=recursion_limit,
            model_name=model.model_name,
            thread_id=selected_thread,
            lock=persistence.lock,
            list_sessions=persistence.list_sessions,
            approval_required=approval_required,
        )
