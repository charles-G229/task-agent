"""Locate repository resources without importing the Agent product."""

from pathlib import Path


def checkout_root() -> Path | None:
    """Return the editable checkout root, or None for a standalone installation."""
    package = Path(__file__).resolve().parent
    root = package.parents[2]
    if (
        package == root / "devtools" / "src" / "task_agent_devtools"
        and (root / "devtools" / "pyproject.toml").is_file()
        and (root / "project" / "records.json").is_file()
    ):
        return root
    return None
