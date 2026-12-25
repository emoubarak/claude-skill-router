#!/usr/bin/env python3
"""Claude Code's UserPromptSubmit hook: tell Claude which skills fit this prompt, so it loads all of them.

The routing is in prompt_router/skills/core.py. Mode: PROMPT_ROUTER_SKILLS_MODE = both (default), rules, reminder, off.
Rules: ~/.config/prompt-router/rules.json, then <repo>/.claude/prompt-router.json for every parent of the cwd.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from prompt_router.skills import core, hook  # noqa: E402
from prompt_router.skills.adapters import claude_code  # noqa: E402


def candidates(prompt, cwd, cfg=None):
    """Kept for bench/offline.py."""
    return core.candidates(prompt, cwd, claude_code, cfg)


if __name__ == "__main__":
    hook.run(claude_code)
