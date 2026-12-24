import { router, SETTINGS } from './classify'
import { state } from './turn'
import type { Effort, Level } from './classify'
import type { RouterConfig } from './router-core'

type Verdict = { level: Level | null; source: string | null; note: string | null }

const TEXT = SETTINGS.text

const fill = (template: string, values: Record<string, string>) =>
  template.replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole)

export async function classifyPrompt($: any, prompt: string, _mode: string, current?: Level): Promise<{ verdict?: Verdict; note?: string }> {
  if (state.problem) {
    return { note: fill(TEXT.inactive, { why: state.problem }) }
  }
  const rows = await $.session.messages()
  const previous = Array.isArray(rows) ? (rows.findLast(row => row.role === 'assistant' && row.text)?.text ?? '') : ''
  const { data, error } = await router($, ['classify'], JSON.stringify({ prompt, previous, current: current ?? null }))
  const why: string | undefined = error ?? data?.note ?? undefined

  return { verdict: data, note: why ? fill(TEXT.noKey, { why, keyEnv: why.split(' ')[0] ?? '' }) : undefined }
}

// Interactive sessions start in `defaultMode`; /route off holds for that session only. Origins listed in `envOnly`
// ('sdk' is claude -p) are routed only when CLAUDE_ROUTE=auto.
export const config: RouterConfig<Verdict> = {
  modes: state.modes,
  autoModes: ['auto'],
  defaultMode: SETTINGS.defaultMode,
  people: SETTINGS.people,
  envOnly: SETTINGS.envOnly,
  routes: state.routes as RouterConfig<Verdict>['routes'],
  decide: (verdict, current) => verdict?.level ?? current,
  sourceOf: verdict => verdict?.source ?? undefined,
  order: () => state.order,
  familyOf: () => undefined, // the command holds the floor, from the session's own model
  text: {
    description: TEXT.description,
    argumentHint: TEXT.argumentHint,
    status: s =>
      fill(TEXT.status, {
        forced: s.mode === 'auto' ? '' : TEXT.forced,
        level: s.level,
        effort: s.effort ?? '',
        answered: s.answered ? fill(TEXT.answered, { model: s.answered }) : '',
      }),
    current: (mode, route) => fill(TEXT.current, { mode, route: route ?? TEXT.noRoute }),
    unknown: (wanted, known) => fill(TEXT.unknown, { wanted, modes: known.join(', ') }),
    set: mode => (mode === 'off' ? TEXT.setOff : fill(TEXT.set, { mode })),
    offAfterModel: TEXT.offAfterModel,
    offAfterEffort: TEXT.offAfterEffort,
    offAtLaunch: TEXT.offAtLaunch,
    turn: (model, effort) => fill(TEXT.turn, { model, effort: effort ?? '' }),
  },
}
