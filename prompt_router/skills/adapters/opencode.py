"""opencode 2: the plugin in adapters/opencode calls `prompt-router hook --harness opencode` for each prompt."""
import os

from .codex import message, reminder  # noqa: F401  (a skill is loaded by reading its SKILL.md)

repo_folders = [".opencode", ".agents"]


def skill_dirs():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return [os.path.join(base, "opencode", "skills"), os.path.expanduser("~/.agents/skills")]
