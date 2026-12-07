"""共同初始化与入口持有资源的行为回归。"""

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from task_agent.bridge import Bridge
from task_agent.session import SessionError
from task_agent.session_factory import open_chat_session
from task_agent.workspace import Workspace
from tests.test_postgres_sessions import controlled_model


class SessionFactoryTests(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workspace = Workspace(self.root)
        self.opened = False
        self.closed = 0
        self.persistence = SimpleNamespace(
            saver=InMemorySaver(),
            lock=lambda thread_id: nullcontext(),
            list_sessions=Mock(return_value=[]),
        )
        self.model = controlled_model()
        self.enterContext(patch("task_agent.session_factory.create_model", return_value=self.model))
        self.enterContext(patch("task_agent.session_factory.open_postgres", self.database))

    @contextmanager
    def database(self) -> Iterator[SimpleNamespace]:
        self.assertFalse(self.opened)
        self.opened = True
        try:
            yield self.persistence
        finally:
            self.opened = False
            self.closed += 1

    def test_factory_releases_connection_when_consumer_raises(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "consumer failed"):
            with open_chat_session(
                self.workspace, trace_dir=self.root, recursion_limit=16, approval_required=False
            ) as session:
                self.assertTrue(self.opened)
                self.assertTrue(session.thread_id)
                raise RuntimeError("consumer failed")
        self.assertFalse(self.opened)
        self.assertEqual(self.closed, 1)

    def test_graph_initialization_failure_releases_connection(self) -> None:
        with (
            patch("task_agent.session_factory.build_graph", side_effect=RuntimeError("build")),
            self.assertRaisesRegex(RuntimeError, "build"),
            open_chat_session(
                self.workspace, trace_dir=self.root, recursion_limit=16, approval_required=True
            ),
        ):
            self.fail("initialization should fail")
        self.assertFalse(self.opened)
        self.assertEqual(self.closed, 1)

    def test_continue_selects_latest_and_empty_history_closes_connection(self) -> None:
        self.persistence.list_sessions.return_value = [SimpleNamespace(thread_id="latest")]
        with open_chat_session(
            self.workspace,
            trace_dir=self.root,
            recursion_limit=16,
            approval_required=True,
            continue_session=True,
        ) as session:
            self.assertEqual(session.thread_id, "latest")
            self.persistence.list_sessions.assert_called_once_with(self.root, 1, 0)
        self.persistence.list_sessions.return_value = []
        with (
            self.assertRaises(SessionError),
            open_chat_session(
                self.workspace,
                trace_dir=self.root,
                recursion_limit=16,
                approval_required=True,
                continue_session=True,
            ),
        ):
            self.fail("empty history should fail")
        self.assertEqual(self.closed, 2)

    def test_approval_flag_applies_to_both_session_and_graph(self) -> None:
        for required in (False, True):
            target = f"outputs/approval-{required}.txt"
            self.model.bind_tools.return_value = FakeMessagesListChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "write",
                                "name": "write_file",
                                "args": {"path": target, "content": "hello"},
                            }
                        ],
                    ),
                    AIMessage(content="done"),
                ]
            )
            with (
                self.subTest(required=required),
                open_chat_session(
                    self.workspace,
                    trace_dir=self.root,
                    recursion_limit=16,
                    approval_required=required,
                    thread_id=f"approval-{required}",
                ) as session,
            ):
                self.assertEqual(session.approval_required, required)
                with redirect_stdout(StringIO()):
                    session.turn("write hello")
                snapshot = session.snapshot()
                self.assertEqual(snapshot.values["approval_required"], required)
                self.assertEqual(bool(snapshot.next), required)
                self.assertEqual((self.root / target).exists(), not required)

    def test_bridge_holds_connection_until_close_and_keeps_approval_enabled(self) -> None:
        bridge = Bridge(StringIO())
        self.addCleanup(bridge.close)
        state = bridge.initialize({"workspace": str(self.root), "thread_id": "selected"})
        self.assertTrue(self.opened)
        self.assertEqual(state["thread_id"], "selected")
        self.assertTrue(bridge.require_session().approval_required)
        bridge.close()
        bridge.close()
        self.assertFalse(self.opened)
        self.assertEqual(self.closed, 1)

    def test_bridge_state_failure_rolls_back_and_allows_retry(self) -> None:
        bridge = Bridge(StringIO())
        self.addCleanup(bridge.close)
        with patch.object(bridge, "state", side_effect=SessionError("state")):
            with self.assertRaisesRegex(SessionError, "state"):
                bridge.initialize({"workspace": str(self.root)})
        self.assertIsNone(bridge.session)
        self.assertFalse(self.opened)
        bridge.initialize({"workspace": str(self.root)})
        self.assertTrue(self.opened)
        bridge.close()
        self.assertEqual(self.closed, 2)
