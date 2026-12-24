"""Codex CLI: a UserPromptSubmit command hook (same input and output as Claude Code's), skills read from SKILL.md."""
import os

repo_folders = [".agents", ".codex"]
message = ("[skills] Skills that fit this message: {skills}. Before any other action, read their SKILL.md; skip one "
           "only if it is clearly off topic. Also use any other skill from your list that applies.")
reminder = ("[skills] Before acting, go through your skill list and read the SKILL.md of EVERY skill that applies to "
            "this message (often several). If none applies, carry on without mentioning it.")


def skill_dirs():
    codex = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    return [os.path.expanduser("~/.agents/skills"), os.path.join(codex, "skills")]
