---
name: skill-router
description: Check which skills the user's rules match for a prompt, or fix a rule that missed or over-matched. Use when a skill was skipped or wrongly suggested.
---

- What matches: `printf %s "$PROMPT" | skill-router suggest --harness <claude-code|codex|opencode|pi>`.
- Rules live in `rules.json` in the folder of `skill-router config --path`; a repo adds its own. Use the user's words.
- Setup trouble: `skill-router doctor`.
