---
name: model-router
description: Ask which configured model and effort a task deserves, send it there, or check for unknown or superseded model ids. Use before delegating a task to another model, or when routing looks wrong.
---

`model-router --help` lists every verb.

- Which model: `printf %s "$TASK" | model-router route` prints JSON (level, model, effort, warnings).
- Send it there: `printf %s "$TASK" | model-router run`.
- Never go below the model the user picked: pass `--floor <their model id>` (and `--effort`).
- Deciding: the owner's rules, then the decision model of their `[classifier]` when `type = "model"`.
- Force a level: `--level <name>`; names are in `model-router levels`.
- Model ids look stale: `model-router models`, then tell the user; do not edit their config unasked.
- Setup trouble: `model-router doctor`.
