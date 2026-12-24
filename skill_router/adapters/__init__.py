"""One adapter per harness: where its skills are and how to word the suggestion."""
from . import claude_code, codex, opencode, pi

ADAPTERS = {"claude-code": claude_code, "codex": codex, "opencode": opencode, "pi": pi}
