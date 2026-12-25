"""The command-hook protocol Claude Code and Codex share: a JSON object on stdin, added context on stdout.
Fails open: any error means silence, never a blocked prompt."""
import json
import os
import sys

from .core import context


def run(adapter):
    try:
        d = json.load(sys.stdin)
        ctx = context((d.get("prompt") or "").strip(), d.get("cwd") or os.getcwd(), d.get("session_id"), adapter)
    except Exception:
        return
    if ctx:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ctx}},
                         ensure_ascii=False))
