"""One adapter per harness: where its skills are and how to word the suggestion."""
from . import claude_code, codex, pi

ADAPTERS = {"claude-code": claude_code, "codex": codex, "pi": pi}
