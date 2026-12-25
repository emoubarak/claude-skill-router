# prompt-router

On every prompt, two questions: **which of my skills does it need, and which model should do it?** Answered by rules in
your own words, by a decision model you pick, or both. Each half works alone.

[![tests](https://github.com/emoubarak/prompt-router/actions/workflows/tests.yml/badge.svg)](https://github.com/emoubarak/prompt-router/actions/workflows/tests.yml)

| | Rules | Decision model (optional) | Where it acts by itself |
|---|---|---|---|
| Skills | a regex per skill | drops the suggestions that do not fit | Claude Code, Codex, opencode, pi |
| Model | a regex per level | decides what no rule settles | Claude Code |

Everywhere else, call `prompt-router suggest` or `prompt-router route`.

## Skills: load every one that applies

With a handful of skills, Claude picks the right one. With a hundred, it does not: on my own prompts, replayed
against my real setup, Claude loaded only **57%** of the skills a request needed, and every needed skill in only
**half** of the requests. Descriptions alone are not enough. "Check the Search Console alerts for the agency site"
loaded the browser skill and skipped the SEO skill, whose description contains that exact phrase.

prompt-router is a `UserPromptSubmit` hook plus the bench that measures it:

| Held-out prompts (77 needing skills, 40 needing none, 2 passes) | Without | With prompt-router |
|---|---|---|
| Needed skills loaded (recall) | 57% | **84%** |
| Requests where every needed skill loaded | 52% | **82%** |
| Prompts needing no skill left clean | 99% | 95% |

A third set drawn after the last fixes, never used for tuning, gave the same picture: recall 74% to **93%**, every
needed skill in 59/80 to **74/80** requests (final version, after an independent code review). Replayed **in the
middle of real sessions** (the transcript cut just before the prompt, then `--resume`), 28 prompts: recall 43% to
**80%**, every needed skill in 8/23 to **18/23**. A fifth set, drawn after the last rule fix: 82% to **94%**, 42/50 to
**47/50**, no change on prompts that need no skill (23/25 both).

Measured with Claude Opus 5.5 in Claude Code 2.1.328, 80 to 95 skills per session depending on the repo (global,
project and plugin), real prompts from 75 days of work. Labels were proposed by four labelling agents and reviewed in
a second pass. Details and caveats: [bench/README.md](bench/README.md).

## How it works

On each prompt the hook adds one or two lines to Claude's context:

1. **Rules in your words.** A regex per skill, written from how *you* ask for things ("the notifs of the search
   console", "make it a skill", "post it on X"), filtered by the current directory for project skills, each skill
   named once per session. Claude still decides: the line says "load these before acting, skip one only if it is
   clearly off topic".
2. **A reminder** that a request often needs several skills (content + video + ticket), so Claude does not stop at
   the first match.

Each half alone gave the same gain on the dev set (66% to 84% recall), together 89%, and 93% once the injected
line said "before any other action" instead of "each one that really applies". Fixing four descriptions took it to
96% on that dev set, which was used for tuning; compare with the held-out numbers above.

It costs about 150 tokens per prompt (median, measured) and about 20 ms. No model call unless you add the filter, no server, no dependency.

## Install

Linux or macOS, Python 3.11 or later, no dependencies.

```sh
git clone https://github.com/emoubarak/prompt-router
ln -s "$PWD/prompt-router/prompt-router" ~/.local/bin/prompt-router
prompt-router install
prompt-router doctor
```

As a Claude Code plugin, for skills:

```
/plugin marketplace add emoubarak/prompt-router
/plugin install prompt-router@prompt-router
```

Configuration lives in `~/.config/prompt-router/` (`PROMPT_ROUTER_HOME` moves it): `rules.json` for skills,
`config.toml` for everything else (start from [examples/](examples/)), keys in `secrets.env` (mode 600).

Skill rules go in `~/.config/prompt-router/rules.json` (start from
[examples/rules.example.json](examples/rules.example.json)); a repo can add its own in `.claude/prompt-router.json`.

```json
{
  "rules": [
    {"skill": "seo", "pattern": "\\bseo\\b|search console|semrush|backlinks?", "why": "SEO"},
    {"skill": "invoices", "pattern": "invoices?|receipts?", "cwd": "/accounting\\b", "why": "bookkeeping repo only"}
  ],
  "replaces": [{"if": "channel-video", "drop": "video"}],
  "always_available": ["recall"]
}
```

Modes (`PROMPT_ROUTER_SKILLS_MODE`): `both` (default), `rules`, `reminder`, `off`.

Skills from plugins or built into Claude Code have no folder to check: list them in `always_available`, or their
rules never fire. Project skills are suggested only inside their repo (the hook looks for
`<parent>/.claude/skills/<name>`). A repo's `.claude/prompt-router.json` can add rules but cannot change the injected
text.

### A decision model over the rules

```toml
[skills.filter]
provider = "jev"      # or openrouter, openai, ollama, custom, command
threshold = 0.10
```

The rules propose, the model removes what does not fit, within 1 second. On failure every suggestion stays. On my
prompts with Jev: precision 0.645 to 0.726, recall 0.727 to 0.707. The request and the descriptions of the suggested
skills are sent to that provider; a prompt that mentions a password is not.

### Other harnesses

Same rules, their own skill folders and wording. None has been run in a live session yet, only against the hook
contract in tests.

| Harness | Connect | Skill folders |
|---|---|---|
| Codex CLI | merge [adapters/codex/hooks.json](adapters/codex/hooks.json) into `~/.codex/hooks.json`, then trust it with `/hooks` ([docs](https://learn.chatgpt.com/docs/hooks)) | `~/.agents/skills`, `~/.codex/skills`, `<repo>/.agents/skills` |
| pi | copy [adapters/pi/prompt-router.ts](adapters/pi/prompt-router.ts) into `~/.pi/agent/extensions/` | `~/.pi/agent/skills`, `~/.agents/skills`, `<repo>/.pi/skills` |
| opencode 2 | copy [adapters/opencode/prompt-router.js](adapters/opencode/prompt-router.js) into `~/.config/opencode/plugins/` ([docs](https://opencode.ai/v2/docs/build/plugins)) | `~/.config/opencode/skills`, `~/.agents/skills`, `<repo>/.opencode/skills` |
| any other | run `prompt-router suggest` from whatever hook it has | `skill_dirs` in config.toml |

The opencode adapter takes the project folder from the process's working directory, the hooks giving none.

## Use

### The right model for each task

```sh
printf 'rename foo to bar' | prompt-router route          # level, model, effort and warnings, as JSON
printf 'why does this deadlock?' | prompt-router run      # the same, then sent to that level's engine
prompt-router route --floor your-main-model "fix a typo"  # never below the model you picked
prompt-router models                                      # unknown or superseded model ids
```

Name your levels and rules in `config.toml`. Put a private task on stdin, not on the command line. `prompt-router --help` lists every verb.

### Automatic model routing in Claude Code

A plugin that routes each prompt you type. It calls the command above, so both read the same rules.

```sh
python3 tools/build.py
claude --plugin-dir dist/prompt-router-models
```

To load it in every session, build into your skills folder with `--out ~/.claude/skills/prompt-router-models`. Needs Claude
Code with plugin hooks modules (tested with 2.1.357). See [docs/instance.md](docs/instance.md).

- `/route auto|off|<level>`.
- Your choice wins: `/model`, `/effort`, their pickers, an effort changed with the keyboard, or `--model` and `--effort`
  at launch turn routing off.
- **Never below the model you picked.** Routing only replaces your session's model with a strictly higher one, never
  lowers your effort, and leaves a model it cannot place alone. To save money, start sessions on the lowest model you
  accept and let it move up. `/route <level>` is a choice of yours and can go lower.
- Inside a conversation the model only moves up, because a switch writes the history to the prompt cache again.

## Configuration

### Model levels and classifier

| Table | What it sets |
|---|---|
| `[[levels]]` | weakest first: `name`, `model`, `effort`, `criteria`, `also` (ids that count as this level), `min_confidence`, `explicit_only`, `engine` |
| `[engine]` | what `run` calls: `type = "command"` (any CLI agent, `{model}` and `{effort}` filled in) or `"openai"` (any compatible endpoint: `base_url`, `api_key_env`) |
| `[classifier]` | `type = "rules"` (default) or `"model"` (below). `"engine"` and `"systemone"` ask a model without trying the rules first |
| `[[rules]]`, `default_level` | for `rules`: `pattern` and `level` |
| `[safety]` | `sensitive_pattern`, `sensitive_level`, `keep_effort` |
| `[catalog]`, `[superseded]` | where existing ids are listed (`url`, `command`, `file`), and replacements you declare |

### Decide with a model

With `type = "model"`, a matching rule still decides, for free. Anything else is put to a decision model:

| `provider` | Needs | Key read from |
|---|---|---|
| `jev` (default) | nothing else | `TYPESAFE_API_KEY` |
| `openrouter`, `openai` | `model` | `OPENROUTER_API_KEY`, `OPENAI_API_KEY` |
| `ollama` | `model` | none |
| `custom` | `base_url`, `model` | `key_env`, if set |
| `command` | `command`, and `model` if it holds `{model}` | your agent's own |

It gets 5 seconds (`timeout_ms`). If it fails, the level stays as it is and `note` says why.

A configured id is reported as superseded when the catalog, a session or `[superseded]` shows a higher version of it, and
as unknown when a catalog is configured and does not list it. Without a catalog, unknown ids cannot be detected.

A 0.1 `config.json` is converted with `prompt-router migrate config.json`; `tools/build.py --instance` does it by itself.

## Write the rules from your history, not from your skills

The useful words are the ones you type, not the ones in the descriptions. `bench/extract.py` pulls every prompt from
your transcripts with the skills Claude loaded after it: read the misses and copy your phrasing into the patterns.
`bench/offline.py gold.jsonl` scores the rules alone in a second (a rule only counts if its skill exists on the machine,
as in the hook).

## Measure it on your own setup

`bench/bench.py` replays a labelled set of your prompts through `claude -p` against a **copy** of `~/.claude`
(`CLAUDE_CONFIG_DIR`), in each prompt's original directory, with a guard hook that lets Claude choose skills and read
files but denies every action. Your real config, usage counters and history are untouched. Change one thing per copy
(a hook, a description, a `skillOverrides` entry) and compare. The method and the results are in [bench/README.md](bench/README.md).

## Keep the rules current

Rules rot: you start a new project, you phrase things differently. `maintenance/review.py` reads the log the hook
writes and your transcripts, and lists per skill: suggested then loaded, suggested and ignored (pattern too wide),
loaded without a suggestion (words missing, with your prompt quoted), plus your own complaints ("you skipped the
skill"). Run it weekly; with `--gold` it also re-scores the rules so an edit that hurts shows up.

## What did not help

- **Hiding skills** (`skillOverrides: name-only` on 17 overlapping third-party skills): same recall, more noise on
  prompts that need no skill.
- **Renaming skills**: names were already explicit; with the router you no longer need to remember them.
- **The listing budget** was not the cause on my setup once raised (`skillListingBudgetFraction: 0.02`), but check
  yours: `claude --debug` logs "Skill listing over budget" when descriptions get dropped, and a dropped description
  is a skill Claude will almost never pick.

Also found on the way: a `description:` spanning several lines with a `: ` inside is not valid YAML, and Claude Code
silently falls back to the skill's title. Quote it or use `>-`.

## Scope

- Owns the choice of skills and of level, model and effort, their suggestion log, the bench and, in Claude Code, `/route` and a cost report.
- Does not load skills, run the task or block a prompt: the agent and your engine do.
- The bench, `extract.py`, `review.py` and automatic model routing are for Claude Code only.

## Works with

Nothing required. Any CLI agent or OpenAI-compatible endpoint you name.

## Privacy

With rules only, nothing leaves your machine. With a decision model, the prompt (and, for routing, the end of the
previous reply) goes to the provider you named, with token-shaped strings masked; a prompt matching the sensitive
pattern is never sent. Masking is pattern matching. The skill hook logs the suggestions and the first 160 characters
of each prompt to `~/.local/share/prompt-router/skills.jsonl`; `PROMPT_ROUTER_SKILLS_LOG=""` turns it off.

## Data sources

- Each prompt and its directory: the harness hook or stdin; for Claude Code the official [UserPromptSubmit hook](https://code.claude.com/docs/en/hooks).
- Rules, installed skills: local files.
- Decisions: local rules, or the provider of your `[classifier]` or `[skills.filter]`.
- Model ids: your `[catalog]`, and models seen in sessions. Cost report: local transcripts and `replay/prices.json`.
- History (`bench/extract.py`, `maintenance/review.py`): local transcripts. The bench calls [`claude -p`](https://code.claude.com/docs/en/headless).

## Tests

```sh
python3 -m unittest discover -s tests
python3 tools/build.py && claude plugin test dist/prompt-router-models
```

Both run offline.

## Limits

- The hook suggests at most 5 skills per prompt, each once per session. Claude decides whether to load them.
- The skill figures come from one user, prompts in French, one model. See [bench/README.md](bench/README.md).
- The model adapter's launch-flag check reads `/proc/self/cmdline`: Linux only.
- Model versions are read from ids; a vendor that renames a line needs `[superseded]`.

This repository merges the former `claude-skill-router` and `model-router`.

## License

MIT
