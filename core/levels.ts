export type Level = 'haiku' | 'sonnet' | 'opus' | 'max'
export type Effort = 'low' | 'medium' | 'high' | 'xhigh'

export const LEVELS: Level[] = ['haiku', 'sonnet', 'opus', 'max']
// max is Opus at the highest effort: same model, so same rank (changing only the effort keeps the prompt cache).
export const MODEL_RANK: Record<Level, number> = { haiku: 0, sonnet: 1, opus: 2, max: 2 }

export const up = (level: Level): Level => LEVELS[Math.min(LEVELS.indexOf(level) + 1, LEVELS.length - 1)] as Level

// Inside a conversation the model only moves up: switching models makes Claude Code write the whole history to the
// prompt cache again, at a higher price than reading it, so going back down to save money usually costs more. Effort
// alone can come back down (max to opus) since it keeps the cache. A new conversation (start, /clear) chooses freely; a
// compaction does not, it carries the same work on. An unsure verdict (< 0.6) moves up one level (never to max), and Haiku must be clear-cut
// (`haikuSure`, per variant).
export function decideLevel(raw: Level, confidence: number, current: Level | undefined, haikuSure: number): Level {
  let level = raw
  if (confidence < 0.6) {
    level = raw === 'max' || raw === 'opus' ? 'opus' : up(raw)
  } else if (raw === 'haiku' && confidence < haikuSure) {
    level = 'sonnet'
  }
  if (!current || MODEL_RANK[level] >= MODEL_RANK[current]) {
    return level
  }

  return current === 'max' ? 'opus' : current
}

// The family of the model that answered, from its id or alias.
export const familyOf = (model: string | undefined): Level | undefined =>
  /opus/i.test(model ?? '') ? 'opus' : /sonnet/i.test(model ?? '') ? 'sonnet' : /haiku/i.test(model ?? '') ? 'haiku' : undefined
