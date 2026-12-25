"""pi: the extension in adapters/pi calls `prompt-router hook --harness pi` before each run."""
import os

from .codex import message, reminder  # noqa: F401  (pi also loads a skill by reading its SKILL.md)

repo_folders = [".pi", ".agents"]


def skill_dirs():
    agent = os.environ.get("PI_CODING_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
    return [os.path.join(agent, "skills"), os.path.expanduser("~/.agents/skills")]
