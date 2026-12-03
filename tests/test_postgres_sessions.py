"""显式配置 AGENT_TEST_DATABASE_URL 后验证真实 PostgreSQL 跨进程会话。"""

import os
import subprocess
import sys
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from enterprise_agent.__main__ import main
from enterprise_agent.graph import build_graph
from enterprise_agent.persistence import PersistenceError, open_postgres
from enterprise_agent.tools import build_tools
from enterprise_agent.workspace import Workspace


def controlled_response(messages: Sequence[BaseMessage]) -> AIMessage:
    return AIMessage(content="受控模型已完成本轮")


def controlled_model() -> Mock:
    model = Mock(spec=BaseChatModel)
    model.model_name = "controlled-postgres-test-model"
    model.bind_tools.return_value = RunnableLambda(controlled_response)
    return model


def run_child() -> int:
    """每个子进程通过真实 CLI 和数据库完成一轮，然后关闭连接并退出。"""
    workspace, trace_dir, thread_id, question, mode = sys.argv[1:]
    arguments = [
        "enterprise-agent",
        "chat",
        "--workspace",
        workspace,
        "--trace-dir",
        trace_dir,
    ]
    inputs = [question, "/exit"]
    if mode == "continue":
        arguments.append("--continue")
    elif mode == "picker":
        inputs = ["/sessions", "1", question, "/exit"]
    else:
        arguments.extend(["--thread-id", thread_id])
    with (
        patch("sys.argv", arguments),
        patch("builtins.input", side_effect=inputs),
        patch("enterprise_agent.__main__.create_model", return_value=controlled_model()),
    ):
        return main()


@skipUnless(os.environ.get("AGENT_TEST_DATABASE_URL"), "需要显式设置 AGENT_TEST_DATABASE_URL")
class PostgresSessionTests(TestCase):
    def setUp(self) -> None:
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        directory = self.resources.enter_context(TemporaryDirectory())
        self.root = Path(directory) / "workspace"
        self.root.mkdir()
        self.trace_dir = Path(directory) / "runs"
        self.database_url = os.environ["AGENT_TEST_DATABASE_URL"]
        self.resources.enter_context(
            patch.dict(os.environ, {"AGENT_DATABASE_URL": self.database_url})
        )
        self.persistence = self.resources.enter_context(open_postgres())
        self.thread_ids = [f"session-test-{uuid4()}", f"session-test-{uuid4()}"]
        self.addCleanup(self.delete_test_threads)

    def delete_test_threads(self) -> None:
        for thread_id in self.thread_ids:
            self.persistence.saver.delete_thread(thread_id)
            self.persistence.connection.execute(
                "DELETE FROM agent_sessions WHERE thread_id = %s", (thread_id,)
            )

    def child(
        self, thread_id: str, question: str, root: Path | None = None, *, mode: str = "explicit"
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment["AGENT_DATABASE_URL"] = self.database_url
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "from tests.test_postgres_sessions import run_child; raise SystemExit(run_child())",
                str(root or self.root),
                str(self.trace_dir),
                thread_id,
                question,
                mode,
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )

    def test_independent_processes_restore_and_isolate_sessions(self) -> None:
        thread_id, other_thread_id = self.thread_ids
        first = self.child(thread_id, "先讨论 sales.csv")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.child(thread_id, "继续上一轮的文件讨论")
        self.assertEqual(second.returncode, 0, second.stderr)
        workspace = Workspace(self.root)
        graph = build_graph(
            controlled_model(), build_tools(workspace), checkpointer=self.persistence.saver
        )
        snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
        messages = snapshot.values["messages"]
        self.assertEqual(
            [message.type for message in messages], ["system", "human", "ai", "human", "ai"]
        )
        self.assertEqual(messages[1].content, "先讨论 sales.csv")
        self.assertEqual(messages[3].content, "继续上一轮的文件讨论")
        self.assertEqual(snapshot.values["workspace_root"], str(self.root.resolve()))
        self.assertEqual(snapshot.next, ())

        independent = self.child(other_thread_id, "独立会话")
        self.assertEqual(independent.returncode, 0, independent.stderr)
        separate = graph.get_state({"configurable": {"thread_id": other_thread_id}})
        self.assertEqual(
            [message.type for message in separate.values["messages"]], ["system", "human", "ai"]
        )
        self.assertNotIn("sales.csv", str(separate.values["messages"]))

        another_root = self.root.parent / "another-workspace"
        another_root.mkdir()
        rejected = self.child(thread_id, "不能访问另一目录", another_root)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertIn("Workspace", rejected.stderr)
        unchanged = graph.get_state({"configurable": {"thread_id": thread_id}})
        self.assertEqual(unchanged.values["messages"], messages)
        self.assertEqual(unchanged.values["workspace_root"], str(self.root.resolve()))

    def test_distinct_connections_contend_for_same_thread_lock(self) -> None:
        thread_id, other_thread_id = self.thread_ids
        with open_postgres() as another:
            with self.persistence.lock(thread_id):
                with self.assertRaises(PersistenceError), another.lock(thread_id):
                    self.fail("同一 thread_id 的第二个数据库连接获取了运行锁")
                with another.lock(other_thread_id):
                    pass
            with another.lock(thread_id):
                pass

    def test_catalog_backfills_saved_sessions_refreshes_and_filters_workspace(self) -> None:
        thread_id, other_thread_id = self.thread_ids
        self.assertEqual(self.persistence.list_sessions(self.root), [])
        first = self.child(thread_id, "第一轮标题")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.persistence.connection.execute(
            "DELETE FROM agent_sessions WHERE thread_id = %s", (thread_id,)
        )
        sessions = self.persistence.list_sessions(self.root)
        self.assertEqual([item.thread_id for item in sessions], [thread_id])
        self.assertEqual(sessions[0].title, "第一轮标题")
        self.assertLessEqual(sessions[0].created_at, sessions[0].updated_at)
        row = self.persistence.connection.execute(
            "SELECT checkpoint_id FROM agent_sessions WHERE thread_id = %s", (thread_id,)
        ).fetchone()
        self.assertIsNotNone(row)

        second = self.child(thread_id, "后续问题")
        self.assertEqual(second.returncode, 0, second.stderr)
        refreshed = self.persistence.list_sessions(self.root)
        self.assertEqual(refreshed[0].title, "第一轮标题")
        self.assertEqual(refreshed[0].created_at, sessions[0].created_at)
        self.assertGreater(refreshed[0].updated_at, sessions[0].updated_at)

        other = self.child(other_thread_id, "第二个会话")
        self.assertEqual(other.returncode, 0, other.stderr)
        self.assertEqual(
            self.persistence.list_sessions(self.root, 1, 0)[0].thread_id, other_thread_id
        )
        self.assertEqual(self.persistence.list_sessions(self.root, 1, 1)[0].thread_id, thread_id)
        self.assertEqual(self.persistence.list_sessions(self.root.parent), [])

        self.persistence.saver.delete_thread(thread_id)
        self.assertEqual(
            [item.thread_id for item in self.persistence.list_sessions(self.root)],
            [other_thread_id],
        )

    def test_fresh_process_can_continue_and_pick_saved_session(self) -> None:
        thread_id = self.thread_ids[0]
        first = self.child(thread_id, "保存的任务")
        self.assertEqual(first.returncode, 0, first.stderr)
        continued = self.child(thread_id, "继续最近会话", mode="continue")
        self.assertEqual(continued.returncode, 0, continued.stderr)
        picked = self.child(thread_id, "列表恢复会话", mode="picker")
        self.assertEqual(picked.returncode, 0, picked.stderr)
        self.assertIn("已恢复会话 保存的任务", picked.stdout)
        graph = build_graph(
            controlled_model(),
            build_tools(Workspace(self.root)),
            checkpointer=self.persistence.saver,
        )
        messages = graph.get_state({"configurable": {"thread_id": thread_id}}).values["messages"]
        self.assertEqual(
            [message.content for message in messages if message.type == "human"],
            ["保存的任务", "继续最近会话", "列表恢复会话"],
        )
