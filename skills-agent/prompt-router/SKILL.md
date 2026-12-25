---
name: prompt-router
description: Which skills and which model a prompt needs - ask, delegate to the right model, check the install or edit the rules. Use before delegating a task to another model, or when a skill or a model routing looks wrong.
---

`prompt-router --help` lists every verb.

- Which skills: `printf %s "$TASK" | prompt-router suggest` (rules in `rules.json`).
- Which model: `printf %s "$TASK" | prompt-router route` prints JSON (level, model, effort, warnings).
- Send it there: `printf %s "$TASK" | prompt-router run`.
- Never go below the model the user picked: pass `--floor <their model id>` (and `--effort`).
- Force a level: `--level <name>`; names are in `prompt-router levels`.
- Model ids look stale: `prompt-router models`, then tell the user; do not edit their config unasked.
- A skill was missed or wrongly suggested: fix its pattern in `~/.config/prompt-router/rules.json`.
- Setup trouble: `prompt-router doctor`.
