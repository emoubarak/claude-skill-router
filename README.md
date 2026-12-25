# skill-router

<p align="center"><img src="docs/banner.svg" alt="skill-router: your agent has the skill, make it load it" width="640"></p>

[![tests](https://github.com/emoubarak/skill-router/actions/workflows/tests.yml/badge.svg)](https://github.com/emoubarak/skill-router/actions/workflows/tests.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue) ![No dependency](https://img.shields.io/badge/dependencies-none-brightgreen)

**Your agent has the skill. skill-router makes it load it.** It reads each prompt and tells the agent which skills to
load, by rules written in your own words. It runs in Claude Code, with adapters for [Codex, opencode and
pi](#other-harnesses). On held-out prompts in Claude Code, needed skills loaded went from **57% to 84%**.

<p align="center"><img src="docs/results.svg" alt="Needed skills loaded: 57% without, 84% with" width="480"></p>

Held-out prompts, rules and reminder only, one user, Claude Opus 5.5. Method: [bench/README.md](bench/README.md).

## Install

In Claude Code:

```
/plugin marketplace add emoubarak/skill-router
/plugin install skill-router@skill-router
```

Then copy [examples/rules.example.json](examples/rules.example.json) to `~/.config/skill-router/rules.json` and change
the words to yours. On the next prompt, the agent gets:

```text
$ echo '{"prompt":"check the search console alerts and open a ticket"}' \
  | skill-router hook
# added to the agent's context:
[skills] Skills that fit this message: seo (SEO, Search Console), create-issue (GitHub ticket).
Before any other action, load them with the Skill tool (several calls in the same reply);
skip one only if it is clearly off topic. Also load any other skill from your list that applies.
```

Codex, opencode and pi: see [Other harnesses](#other-harnesses).

## Why

With a handful of skills, an agent picks the right one. With a hundred, it does not. Measured in Claude Code: on my own prompts, replayed
against my real setup, Claude loaded only **57%** of the skills a request needed, and every needed skill in only
**half** of the requests. Descriptions alone are not enough. "Check the Search Console alerts for the agency site"
loaded the browser skill and skipped the SEO skill, whose description contains that exact phrase.

skill-router is a `UserPromptSubmit` hook plus the bench that measures it:

| Held-out prompts (77 needing skills, 40 needing none, 2 passes) | Without | With skill-router |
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

On each prompt the hook adds one or two lines to the agent's context:

1. **Rules in your words.** A regex per skill, written from how *you* ask for things ("the notifs of the search
   console", "make it a skill", "post it on X"), filtered by the current directory for project skills, each skill
   named once per session. The agent still decides: the line says "load these before acting, skip one only if it is
   clearly off topic".
2. **A reminder** that a request often needs several skills (content + video + ticket), so the agent does not stop at
   the first match.

Each half alone gave the same gain on the dev set (66% to 84% recall), together 89%, and 93% once the injected
line said "before any other action" instead of "each one that really applies". Fixing four descriptions took it to
96% on that dev set, which was used for tuning; compare with the held-out numbers above.

It costs about 150 tokens per prompt (median, measured) and about 20 ms. No server and no dependency, and no model call unless you add the filter below.

## Rules

Write your rules in `~/.config/skill-router/rules.json` (start from
[examples/rules.example.json](examples/rules.example.json)); a repo can add its own in `.claude/skill-router.json`.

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

Modes (`SKILL_ROUTER_MODE`): `both` (default), `rules`, `reminder`, `off`.

Skills from plugins or built into the agent have no folder to check: list them in `always_available`, or their
rules never fire. Project skills are suggested only inside their repo (the hook looks for
`<parent>/.claude/skills/<name>`). A repo's `.claude/skill-router.json` can add rules but cannot change the injected
text.

**Privacy.** The hook logs, per prompt, the suggested skills and the first 160 characters of the prompt to
`~/.local/share/skill-router/log.jsonl`, for `review.py`. `SKILL_ROUTER_LOG=""` turns it off. Without the filter, nothing
leaves your machine.

## Filter with a decision model (optional)

In `~/.config/skill-router/config.toml`:

```toml
[filter]
provider = "jev"      # or openrouter, openai, ollama, custom, command
threshold = 0.10
```

The rules propose, the model removes what does not fit, within 1 second. On failure every suggestion stays. On the same
author's prompts with Jev: precision 0.645 to 0.726, recall 0.727 to 0.707, median 0.42 s. The request, its folder and
the descriptions of the suggested skills go to that provider, with token-shaped strings masked. A prompt that mentions
a password is never sent.

| Provider | Settings | Key |
|---|---|---|
| `jev` (default) | none | `TYPESAFE_API_KEY` |
| `openrouter`, `openai` | `model` | `OPENROUTER_API_KEY`, `OPENAI_API_KEY` |
| `ollama` | `model` | none |
| `custom` | `base_url`, `model`, `key_env` | any OpenAI-compatible endpoint |
| `command` | `command = ["..."]` | any agent CLI, prompt on stdin |

To pick the model a task goes to, see [model-router](https://github.com/emoubarak/model-router).

## Use

`skill-router` is also a command (`ln -s "$PWD/skill-router" ~/.local/bin/`, Python 3.9+):

```sh
printf 'audit the seo and open a ticket' | skill-router suggest
skill-router doctor
```

### Other harnesses

Same rules, their own skill folders and wording. None has been run in a live session yet, only against the hook
contract in tests.

| Harness | Connect | Skill folders |
|---|---|---|
| Codex CLI | merge [adapters/codex/hooks.json](adapters/codex/hooks.json) into `~/.codex/hooks.json`, then trust it with `/hooks` ([docs](https://learn.chatgpt.com/docs/hooks)) | `~/.agents/skills`, `~/.codex/skills`, `<repo>/.agents/skills` |
| pi | copy [adapters/pi/skill-router.ts](adapters/pi/skill-router.ts) into `~/.pi/agent/extensions/` | `~/.pi/agent/skills`, `~/.agents/skills`, `<repo>/.pi/skills` |
| opencode 2 | copy [adapters/opencode/skill-router.js](adapters/opencode/skill-router.js) into `~/.config/opencode/plugins/` ([docs](https://opencode.ai/v2/docs/build/plugins)) | `~/.config/opencode/skills`, `~/.agents/skills`, `<repo>/.opencode/skills` |
| any other | run `skill-router suggest` from whatever hook it has | `skill_dirs` in config.toml |

The opencode adapter takes the project folder from the process's working directory, the hooks giving none.

## Configuration

`~/.config/skill-router/`, or `SKILL_ROUTER_HOME`: `rules.json`, and an optional `config.toml` (Python 3.11+) with `mode`,
`rules`, `log`, `state`, `skill_dirs` and `[filter]`. `SKILL_ROUTER_MODE`, `_RULES`, `_LOG`, `_STATE` and `_FILTER`
(`off`, or the table as JSON) win over it.

## Works with

Nothing required. The hook calls a model only if you set `[filter]`. The bench and the weekly review are for Claude Code and need `claude`.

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

- Owns the skill rules hook, its suggestion log, the bench and the weekly review.
- Does not load skills itself (Claude decides), choose a model or block a prompt.
- Adapters for Claude Code, Codex, opencode and pi. The bench, `extract.py` and `review.py` read Claude Code only.
- The bench needs `claude` on the PATH and spends your plan's usage. Without it, the hook and `bench/offline.py` still run.

## Data sources

Links checked 2026-12-24.

- Each prompt and its directory: the official [UserPromptSubmit hook](https://code.claude.com/docs/en/hooks) input, processed locally.
- Filter, if set: the provider of `[filter]`, for Jev its [systemone API](https://api.typesafe.ai/v1/systemone).
- Rules: your `rules.json` and each repo's `.claude/skill-router.json`.
- Installed skills: local `skills/` folders.
- History (`extract.py`, `review.py`): local transcripts under `~/.claude/projects`.
- Bench: [`claude -p`](https://code.claude.com/docs/en/headless), which sends the replayed prompts to the model.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests run the hook as a subprocess with a temporary rules file and `HOME`. CI runs them on every push. The bench
is not part of CI: it spends your Claude plan's usage.

## Limits

- Rules are regular expressions: a phrasing no rule covers gets only the generic reminder.
- The hook suggests at most 5 skills per prompt and each skill once per session. Claude decides whether to load them.
- The figures come from one user, prompts written in French, and one model. See [bench/README.md](bench/README.md).

## License

MIT
