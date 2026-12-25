// The levels and what each means for a session come from the prompt-router command.
import { router } from './classify'
import type { Effort, Level } from './classify'

export const state = {
  modes: ['auto', 'off'] as string[],
  routes: {} as Record<string, { model: string; effort: Effort }>,
  order: [] as string[],
  problem: undefined as string | undefined,
}
const applied: Record<string, { model: string; effort?: Effort }> = {}
const warned: string[] = []

// Reads the configured levels once.
export async function prepare($: any) {
  if (state.order.length) {
    return
  }
  const { data, error } = await router($, ['levels'])
  state.problem = error
  for (const level of data ?? []) {
    state.routes[level.name] = { model: level.model, effort: level.effort }
    state.modes.push(level.name)
    state.order.push(level.name)
  }
}

// The command decides which model the level means for this session: never one below the model the user picked.
export async function step($: any, asked: { level: Level; model: string; effort: string | undefined; forced: boolean }) {
  const key = [asked.level, asked.model, asked.effort, asked.forced].join('|')
  if (!applied[key]) {
    const args = ['apply', '--level', asked.level, '--model', asked.model]
    if (asked.effort !== undefined) {
      args.push('--effort', String(asked.effort))
    }
    const { data } = await router($, asked.forced ? [...args, '--forced'] : args)
    if (!data) {
      return undefined // the command failed: the session's own model and effort stand
    }
    for (const warning of data.warnings as string[]) {
      if (!warned.includes(warning)) {
        warned.push(warning)
        $.ui.toast(`prompt-router: ${warning}`)
      }
    }
    applied[key] = { model: data.model, effort: data.effort ?? undefined }
  }

  return applied[key]
}
