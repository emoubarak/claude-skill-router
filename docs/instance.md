# Your own configuration

The engine is this repository. Your settings live in a folder of your own, outside it, laid over the default variant at
build time:

```
my-router/
  config.json                  merged over variants/default/settings.json
  .claude-plugin/plugin.json   optional: your own name, version, description
  hooks/router.test.ts         optional: tests written for your settings
```

```bash
python3 tools/build.py --instance ~/my-router --out ~/.claude/skills/model-router
python3 tools/build.py --instance ~/my-router --out ~/.claude/skills/model-router --check
```

Any file of the variant can be replaced by putting a file at the same path in your folder. In `config.json`, objects are
merged key by key; strings, numbers and lists replace the default. The config is written into the plugin when it is
built, so rebuild after a change.

| Variable | Meaning | Default |
|---|---|---|
| `MODEL_ROUTER_INSTANCE` | your folder (same as `--instance`) | none |
| `MODEL_ROUTER_OUT` | output folder (same as `--out`) | `dist/<plugin name>` |

Both variables are ignored when `--variant` is given. Keep your folder for this config only: everything in it is copied
into the plugin.

## Keys

| Key | What it sets |
|---|---|
| `routes.<haiku,sonnet,opus,max>` | `model` (alias or full id) and `effort` of each level |
| `classifier` | `url`, `model`, `keyEnv` (name of the variable holding the API key), `timeoutMs`, `haikuSure` (confidence needed for Haiku), `promptChars` and `previousChars` (how much text is sent) |
| `defaultMode` | mode of a new session: `auto`, `off` or a level |
| `people` | prompt origins that are classified |
| `envOnly` | origins classified only when `CLAUDE_ROUTE=auto` |
| `sensitivePattern` | prompts matching it (case insensitive) go to Opus and are not sent |
| `request` | what is sent to the classifier: page title, goal, rules, the two labels, the criteria of each level, question and choice keys |
| `text` | every line the plugin shows; `{name}` placeholders are filled in |

## Example: criteria in another language, pinned model ids

```json
{
  "routes": {
    "haiku": { "model": "claude-haiku-5-5" },
    "opus": { "model": "claude-opus-5-5" }
  },
  "sensitivePattern": "\\b(sudo|password|passwort)\\b",
  "request": {
    "level": { "criteria": { "haiku": "Einfache, mechanische Arbeit." } }
  },
  "text": { "set": "Routing: {mode}." }
}
```

## A variant kept elsewhere

A variant is a folder with `.claude-plugin/plugin.json`, `hooks/` (`hooks.json`, `register.ts`, `classify.ts` holding the
`// @@LEVELS@@` marker, `variant.ts`, tests) and `types/`. `variant.ts` exports `config` (see `RouterConfig` in
`core/router-core.ts`) and `classifyPrompt`. Use it to classify prompts another way while keeping the state machine:

```bash
python3 tools/build.py --variant ~/my-variants/other --out /where/the/plugin/goes
```

`settings.json` is optional in your own variant.

## Cost report

`replay/replay.py` (inside the built plugin) reads `~/.claude/projects`. `MODEL_ROUTER_TRANSCRIPTS` replaces that glob and
`MODEL_ROUTER_PRICES` overrides the price table. To set them for good, put `replay/replay.json` in your folder:

```json
{ "transcripts": ["~/.claude/projects/*/*.jsonl", "~/other-machine/projects/*/*.jsonl"] }
```
