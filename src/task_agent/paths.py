"""Locate checkout resources shared by model configuration and the TUI launcher."""

from pathlib import Path


def checkout_root() -> Path | None:
    """Return the source checkout root, or None for a standalone installation."""
    package = Path(__file__).resolve().parent
    root = package.parents[1]
    if package == root / "src" / "task_agent" and (root / "pyproject.toml").is_file():
        return root
    return None
