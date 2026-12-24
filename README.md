# model-router

A Claude Code plugin that picks the model and effort (Haiku, Sonnet or Opus) for each prompt you type, for people who do
not want to run every "rename this" on the same model as "redesign this".

[![tests](https://github.com/emoubarak/model-router/actions/workflows/tests.yml/badge.svg)](https://github.com/emoubarak/model-router/actions/workflows/tests.yml)

It is not [claude-skill-router](https://github.com/emoubarak/claude-skill-router), which makes Claude load the right
skills. This one only chooses the model and the effort.

## Features

- Each prompt is classified into four levels: Haiku low, Sonnet medium, Opus medium, Opus xhigh (all configurable).
- Inside a conversation the model only moves up, because a model switch writes the history to the prompt cache again.
  Effort can come back down. A new conversation or `/clear` chooses freely; a compaction does not.
- An unsure verdict moves up one level, never as far as Opus xhigh.
- `/route auto|off|haiku|sonnet|opus|max`.
- Your choice wins: `/model`, `/effort`, their pickers, an effort changed with the keyboard, or launching with `--model`
  or `--effort` turns routing off (a `CLAUDE_ROUTE` mode overrides the launch flags).
- A prompt that mentions a password goes to Opus without being sent anywhere; other prompts are sent with token-shaped
  strings masked.
- A report of what routing cost on your own transcripts (`replay/replay.py`).

## What leaves your machine

Classification is done by the TypeSafe API (model `jev-latest`). Each classified prompt, plus the end of the assistant's
previous message, is sent to `api.typesafe.ai`. Masking is pattern matching: it catches common token formats, not every
secret. The password rule looks at your prompt only: if the assistant's reply repeats a password, the end of that reply
goes out with your next prompt, and masking does not recognise an ordinary password. Do not use it on text you may not
send to a third party. Without `TYPESAFE_API_KEY` nothing is sent and your `/model` choice stays, except for a prompt
that mentions a password, which still goes to Opus in `auto`; `/route <level>` still works.

## Scope

- Owns the choice of model and effort for each classified prompt, `/route`, and the cost report.
- Does not run the task, route subagents or load skills.
- Works with Claude Code only, as a [plugin](https://code.claude.com/docs/en/plugins).
- Needs a TypeSafe key for automatic routing. Without it, see [What leaves your machine](#what-leaves-your-machine).

## Data sources

Links checked 2026-12-24.

- Your prompt and the end of the previous reply: read from the session, sent to the official [TypeSafe](https://docs.typesafe.ai) API (`api.typesafe.ai`).
- Cost report: local transcripts under `~/.claude/projects`, with a price table written in `replay.py`.

## Requirements

- Claude Code with plugin hooks modules (tested with 2.1.357).
- Python 3 to build the plugin.
- A TypeSafe API key for automatic routing.

## Install

```bash
git clone https://github.com/emoubarak/model-router
cd model-router
python3 tools/build.py
claude plugin validate dist/model-router
claude --plugin-dir dist/model-router
```

To load it in every session, build into your skills folder:
`python3 tools/build.py --out ~/.claude/skills/model-router`. Export `TYPESAFE_API_KEY` before starting `claude`.

Sessions start in `auto`. `claude -p` is routed only with `CLAUDE_ROUTE=auto`. If you open the model picker with Alt+P,
bind it to `command:model` in `~/.claude/keybindings.json`, otherwise that choice is not seen.

To change models, criteria, wording or the classifier endpoint, see [docs/instance.md](docs/instance.md).

## Tests

```bash
python3 -m unittest discover -s tests
python3 tools/build.py && claude plugin test dist/model-router
```

Both run offline and need no account: the classifier and the engine are stubbed. They do not check that a live session
accepts the configured model names or that the classifier picks good levels.

## Design

- `core/` holds the state machine and the level rules; a variant holds how a prompt is classified. `tools/build.py`
  copies them into one folder.
- The configuration is written into the plugin at build time, so `classify.ts` has no imports and the plugin name is a
  literal, as the hooks engine requires for `$.state`. The cost: rebuild after each change.
- The classifier gets short criteria and at most 2.5 s; past that the turn keeps the current level.
- The level criteria ask for the lowest level that is enough, and the code then leans upward: low confidence moves up,
  Haiku needs 0.85.

## Known limits

- The `--model` / `--effort` launch check reads `/proc/self/cmdline`, so it works on Linux only.
- One classifier protocol (TypeSafe). Another needs your own variant.
- Subagents are not routed.
- The status line shows the model the API reports; the effort shown is the one requested.
- The default routes use model aliases. The tests stub the engine, so set full model ids if a session rejects an alias.

## License

MIT
