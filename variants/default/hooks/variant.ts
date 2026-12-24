import { buildBody, decide, isSensitive, parseAnswer, ROUTES, SETTINGS, URL } from './classify'
import type { Answer } from './classify'
import type { RouterConfig } from './router-core'

const MODES = ['auto', 'off', 'haiku', 'sonnet', 'opus', 'max'] as const
const TEXT = SETTINGS.text

const fill = (template: string, values: Record<string, string>) =>
  template.replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole)

// One verdict for a prompt, plus a status note to show instead of the level (none when the key is there).
export async function classifyPrompt($: any, prompt: string): Promise<{ verdict?: Answer; note?: string }> {
  const key = await $.env.get('@@KEY_ENV@@')
  if (!key) {
    return { note: fill(TEXT.noKey, { keyEnv: '@@KEY_ENV@@' }) }
  }
  const rows = await $.session.messages()
  const previous = Array.isArray(rows) ? (rows.findLast(row => row.role === 'assistant' && row.text)?.text ?? '') : ''
  const call = $.http
    .fetch(URL, {
      method: 'POST',
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(buildBody(prompt, previous)),
    })
    .then(response => (response.ok ? parseAnswer(JSON.parse(response.text)) : undefined))
    .catch(() => undefined)

  return { verdict: await Promise.race([call, $.clock.sleep(SETTINGS.classifier.timeoutMs).then(() => undefined)]) }
}

// Interactive sessions start in `defaultMode`; /route off holds for that session only. Origins listed in `envOnly`
// ('sdk' is claude -p) are routed only when CLAUDE_ROUTE=auto.
export const config: RouterConfig<Answer> = {
  modes: MODES,
  autoModes: ['auto'],
  defaultMode: SETTINGS.defaultMode,
  people: SETTINGS.people,
  envOnly: SETTINGS.envOnly,
  routes: ROUTES,
  decide,
  sensitive: isSensitive,
  text: {
    description: TEXT.description,
    argumentHint: TEXT.argumentHint,
    status: s =>
      fill(TEXT.status, {
        forced: s.mode === 'auto' ? '' : TEXT.forced,
        level: s.level,
        effort: s.effort,
        answered: s.answered ? fill(TEXT.answered, { model: s.answered.replace('claude-', '') }) : '',
      }),
    current: (mode, route) => fill(TEXT.current, { mode, route: route ?? TEXT.noRoute }),
    unknown: (wanted, modes) => fill(TEXT.unknown, { wanted, modes: modes.join(', ') }),
    set: mode => (mode === 'off' ? TEXT.setOff : fill(TEXT.set, { mode })),
    offAfterModel: TEXT.offAfterModel,
    offAfterEffort: TEXT.offAfterEffort,
    offAtLaunch: TEXT.offAtLaunch,
    turn: (model, effort) => fill(TEXT.turn, { model: model.replace('claude-', ''), effort }),
  },
}
