import argparse
import sys
from pathlib import Path
from uuid import uuid4

from langgraph.errors import GraphRecursionError

from .config import create_model
from .graph import build_graph, initial_state
from .persistence import PersistenceError, open_postgres
from .runner import run_graph
from .session import ChatSession, SessionError, run_chat
from .tools import build_tools
from .tui import TuiLaunchError, launch_tui
from .workspace import Workspace, WorkspaceError

DEFAULT_QUESTION = (
    "查看 Workspace 中的 CSV 和说明文件，写一份简短、有来源的报告到 outputs/report.md。"
)


def positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("必须为正整数")
    return number


def thread_identifier(value: str) -> str:
    if not value or len(value) > 128 or any(character.isspace() for character in value):
        raise argparse.ArgumentTypeError("会话标识需为 1 至 128 个字符，且不含空白")
    return value


def parser() -> argparse.ArgumentParser:
    tui_options = argparse.ArgumentParser(add_help=False)
    tui_options.add_argument(
        "--workspace",
        type=Path,
        default=Path("/tmp/agent-file-task"),
        help="任务根目录，默认 %(default)s",
    )
    tui_selection = tui_options.add_mutually_exclusive_group()
    tui_selection.add_argument("--thread-id", type=thread_identifier, help="接续已有会话")
    tui_selection.add_argument("--continue", dest="continue_session", action="store_true")
    tui_options.add_argument("--recursion-limit", type=positive_integer, default=16)
    tui_options.add_argument("--trace-dir", type=Path, default=Path("runs"))
    tui_options.add_argument(
        "--demo", action="store_true", help="使用内置演示检查界面，无需模型或数据库"
    )
    result = argparse.ArgumentParser(
        description="使用 LangGraph 和 DeepSeek 完成 Workspace 文件任务，默认启动 TUI",
        parents=[tui_options],
    )
    commands = result.add_subparsers(dest="command")
    run = commands.add_parser("run", help="运行一次文件任务并保存执行记录")
    run.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    run.add_argument("--workspace", type=Path, required=True, help="已存在的任务文件根目录")
    run.add_argument("--recursion-limit", type=positive_integer, default=16)
    run.add_argument("--trace-dir", type=Path, default=Path("runs"))
    chat = commands.add_parser("chat", help="持续对话，并通过 PostgreSQL 保存会话")
    chat.add_argument("--workspace", type=Path, required=True, help="已存在的任务文件根目录")
    selection = chat.add_mutually_exclusive_group()
    selection.add_argument("--thread-id", type=thread_identifier, help="接续已有会话的标识")
    selection.add_argument(
        "--continue",
        dest="continue_session",
        action="store_true",
        help="接续当前 Workspace 最近的会话",
    )
    chat.add_argument("--recursion-limit", type=positive_integer, default=16)
    chat.add_argument("--trace-dir", type=Path, default=Path("runs"))
    commands.add_parser("tui", parents=[tui_options], help="交互式终端界面，支持流式消息和会话选择")
    result.set_defaults(command="tui")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        workspace = Workspace(args.workspace)
        if args.command == "tui":
            return launch_tui(
                workspace.root,
                thread_id=args.thread_id,
                continue_session=args.continue_session,
                trace_dir=args.trace_dir,
                recursion_limit=args.recursion_limit,
                demo=args.demo,
            )
        model = create_model()
        if args.command == "chat":
            with open_postgres() as persistence:
                thread_id = args.thread_id or str(uuid4())
                if args.continue_session:
                    sessions = persistence.list_sessions(workspace.root, 1, 0)
                    if not sessions:
                        raise SessionError(
                            "当前 Workspace 没有历史会话，去掉 --continue 开始新对话"
                        )
                    thread_id = sessions[0].thread_id
                graph = build_graph(model, build_tools(workspace), checkpointer=persistence.saver)
                session = ChatSession(
                    graph=graph,
                    workspace_root=workspace.root,
                    trace_dir=args.trace_dir,
                    recursion_limit=args.recursion_limit,
                    model_name=model.model_name,
                    thread_id=thread_id,
                    lock=persistence.lock,
                    list_sessions=persistence.list_sessions,
                )
                return run_chat(session)
        graph = build_graph(model, build_tools(workspace))
        run_graph(
            graph,
            initial_state(args.question, workspace.root),
            args.trace_dir,
            args.recursion_limit,
            model.model_name,
        )
        return 0
    except KeyboardInterrupt:
        print("用户中断运行", file=sys.stderr)
        return 130
    except GraphRecursionError:
        print("已达到图执行步数上限，请检查工具调用记录", file=sys.stderr)
        if args.command == "chat":
            print(
                "重启后通过 /sessions 选择原会话，可输入 /retry 接续或 /new 新建会话",
                file=sys.stderr,
            )
        return 2
    except Exception as exc:
        # CLI 边界只显示错误类型，避免第三方异常文本泄露请求或认证信息。
        print(f"运行失败（{type(exc).__name__}）", file=sys.stderr)
        if isinstance(
            exc, (SessionError, PersistenceError, WorkspaceError, FileNotFoundError, TuiLaunchError)
        ) or (args.command == "run" and isinstance(exc, (ValueError, FileNotFoundError))):
            print(str(exc), file=sys.stderr)
        if args.command == "chat":
            print(
                "重启后通过 /sessions 选择原会话，输入 /state 检查状态，按提示接续", file=sys.stderr
            )
        return 1


if __name__ == "__main__":
    sys.exit(main())
