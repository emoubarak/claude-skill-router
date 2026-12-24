"""Claude Code: the UserPromptSubmit plugin hook, skills loaded with the Skill tool."""
import os

repo_folders = [".claude"]
message = ("[skills] Skills that fit this message: {skills}. Before any other action, load them with "
           "the Skill tool (several calls in the same reply); skip one only if it is clearly off topic. "
           "Also load any other skill from your list that applies.")
reminder = ("[skills] Before acting, go through your skill list and load with the Skill tool EVERY skill that applies "
            "to this message (often several: content + video + ticket, site + SEO + browser), project skills included. "
            "If none applies, carry on without mentioning it.")


def skill_dirs():
    return [os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "skills")]
