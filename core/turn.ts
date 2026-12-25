// What a variant with a fixed ladder does: nothing to prepare, and a turn runs what its level says. A variant whose
// levels and models come from outside ships its own hooks/turn.ts (tools/build.py copies this one when it has none).
import { config } from './variant'
import type { Effort, Level } from './classify'

export async function prepare(_$: any): Promise<void> {}

// What the level means for this turn, given the model and effort the session is on; undefined leaves the turn alone.
export async function step(_$: any, asked: { level: Level; model: string; effort: string | undefined; forced: boolean }):
  Promise<{ model: string; effort?: Effort } | undefined> {
  return config.routes[asked.level]
}
