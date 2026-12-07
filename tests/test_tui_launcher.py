"""Frontend launch stays independent from model and database initialization."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from task_agent.__main__ import main, parser
from task_agent.tui import TuiLaunchError, launch_tui


class TuiLauncherTests(TestCase):
    def test_workspace_default_and_explicit_override(self) -> None:
        arguments = parser().parse_args(["tui"])
        self.assertEqual(arguments.workspace, Path("/tmp/agent-file-task"))
        resumed = parser().parse_args(["tui", "--continue"])
        self.assertEqual(resumed.workspace, arguments.workspace)
        self.assertTrue(resumed.continue_session)
        explicit = parser().parse_args(["tui", "--workspace", "another-task"])
        self.assertEqual(explicit.workspace, Path("another-task"))

    def test_default_entry_accepts_tui_options(self) -> None:
        for arguments in [[], ["--continue"], ["--workspace", "another-task", "--demo"]]:
            with self.subTest(arguments=arguments):
                implicit = parser().parse_args(arguments)
                explicit = parser().parse_args(["tui", *arguments])
                self.assertEqual(vars(implicit), vars(explicit))
        with self.assertRaises(SystemExit):
            parser().parse_args(["--continue", "--thread-id", "test"])

    def test_default_entry_launches_tui(self) -> None:
        with (
            patch("sys.argv", ["task-agent"]),
            patch("task_agent.__main__.Workspace") as workspace,
            patch("task_agent.__main__.launch_tui", return_value=0) as launch,
            patch("task_agent.__main__.create_model") as model,
            patch("task_agent.session_factory.open_postgres") as database,
        ):
            self.assertEqual(main(), 0)
        workspace.assert_called_once_with(Path("/tmp/agent-file-task"))
        self.assertEqual(launch.call_args.args[0], workspace.return_value.root)
        model.assert_not_called()
        database.assert_not_called()

    def test_parser_preserves_session_selection_exclusivity(self) -> None:
        with self.assertRaises(SystemExit):
            parser().parse_args(["tui", "--continue", "--thread-id", "test"])

    def test_demo_entry_does_not_initialize_model(self) -> None:
        with TemporaryDirectory() as directory:
            with (
                patch("sys.argv", ["task-agent", "tui", "--workspace", directory, "--demo"]),
                patch("task_agent.__main__.launch_tui", return_value=0) as launch,
                patch("task_agent.__main__.create_model") as model,
                patch("task_agent.session_factory.open_postgres") as database,
            ):
                self.assertEqual(main(), 0)
            model.assert_not_called()
            database.assert_not_called()
            self.assertTrue(launch.call_args.kwargs["demo"])
            self.assertEqual(launch.call_args.args[0], Path(directory).resolve())

    def test_launch_passes_absolute_paths_and_current_python(self) -> None:
        with (
            patch("task_agent.tui.shutil.which", return_value="/test/bun"),
            patch("task_agent.tui.Path.is_dir", return_value=True),
            patch("task_agent.tui.sys.stdin.isatty", return_value=True),
            patch("task_agent.tui.sys.stdout.isatty", return_value=True),
            patch("task_agent.tui.sys.executable", "/test/venv/python"),
            patch("task_agent.tui.os.execve") as execute,
        ):
            launch_tui(
                Path("."),
                thread_id="saved",
                continue_session=False,
                trace_dir=Path("runs"),
                recursion_limit=12,
                demo=False,
            )
        binary, arguments, environment = execute.call_args.args
        self.assertEqual(binary, "/test/bun")
        frontend = Path(__file__).resolve().parents[1] / "apps" / "tui"
        self.assertEqual(arguments[2:4], ["--cwd", str(frontend)])
        self.assertIn(str(Path("runs").resolve()), arguments)
        self.assertEqual(arguments[-2:], ["--thread-id", "saved"])
        self.assertEqual(environment["TASK_AGENT_PYTHON"], "/test/venv/python")
        self.assertEqual(environment.get("PATH"), os.environ.get("PATH"))

    def test_missing_bun_is_actionable(self) -> None:
        with (
            patch("task_agent.tui.checkout_root", return_value=Path("/test/checkout")),
            patch("task_agent.tui.shutil.which", return_value=None),
            patch("task_agent.tui.Path.is_file", return_value=False),
            self.assertRaisesRegex(TuiLaunchError, "Bun"),
        ):
            launch_tui(
                Path("."),
                thread_id=None,
                continue_session=False,
                trace_dir=Path("runs"),
                recursion_limit=16,
                demo=False,
            )

    def test_redirected_stdio_is_rejected_before_exec(self) -> None:
        with (
            patch("task_agent.tui.shutil.which", return_value="/test/bun"),
            patch("task_agent.tui.Path.is_dir", return_value=True),
            patch("task_agent.tui.sys.stdin.isatty", return_value=False),
            self.assertRaisesRegex(TuiLaunchError, "交互式终端"),
        ):
            launch_tui(
                Path("."),
                thread_id=None,
                continue_session=False,
                trace_dir=Path("runs"),
                recursion_limit=16,
                demo=False,
            )
