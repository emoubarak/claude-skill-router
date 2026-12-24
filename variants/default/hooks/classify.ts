// Classifies a prompt with the Jev API (TypeSafe). No imports, so a script can load the built file on its own.
// Everything configurable comes from SETTINGS, written in by tools/build.py from settings.json and your own config.

// @@SETTINGS@@
// @@LEVELS@@
type Choice = { choice: string; confidence: number; probabilities: Record<string, number> }
export type Answer = { level: Choice; followUp: Choice }

export const ROUTES = SETTINGS.routes as Record<Level, { model: string; effort: Effort }>
export const URL = SETTINGS.classifier.url

const REQUEST = SETTINGS.request
const CRITERIA: Record<string, string> = REQUEST.level.criteria
const FOLLOW: Record<string, string> = {
  [REQUEST.followUp.fresh.key]: REQUEST.followUp.fresh.criterion,
  [REQUEST.followUp.continued.key]: REQUEST.followUp.continued.criterion,
}

// A prompt that hands over a password is never sent to the classifier; the rest is sent with secrets masked.
export const isSensitive = (prompt: string) => new RegExp(SETTINGS.sensitivePattern, 'i').test(prompt)

const SECRETS = [
  /\b(sk|pk|rk)[-_][A-Za-z0-9_-]{16,}/g,
  /\b(ghp|gho|ghs|github_pat|glpat|xox[abp])_[A-Za-z0-9_]{16,}/g,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}/g,
  /\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{32,}={0,2}/g,
]

export const redact = (text: string) => SECRETS.reduce((out, pattern) => out.replace(pattern, '[secret]'), text)

export function buildBody(prompt: string, previous: string) {
  const ask = `${REQUEST.requestLabel}\n${redact(prompt.slice(0, SETTINGS.classifier.promptChars))}`
  const text = previous
    ? `${REQUEST.previousLabel}\n${redact(previous.slice(-SETTINGS.classifier.previousChars))}\n\n${ask}`
    : ask
  const instructions = { goal: REQUEST.goal, rules: REQUEST.rules }

  return {
    model: SETTINGS.classifier.model,
    state: { page: { url: '', title: REQUEST.pageTitle, text }, elements: [], recent_actions: [] },
    questions: {
      [REQUEST.level.key]: { type: 'choice', criteria: CRITERIA, instructions },
      [REQUEST.followUp.key]: { type: 'choice', criteria: FOLLOW, instructions },
    },
  }
}

function isChoice(answer: Choice | undefined, options: object): answer is Choice {
  return !!answer && Object.hasOwn(options, answer.choice) && typeof answer.confidence === 'number'
}

export function parseAnswer(body: unknown): Answer | undefined {
  const answers = (body as { answers?: Record<string, Choice> })?.answers
  const level = answers?.[REQUEST.level.key]
  if (!isChoice(level, CRITERIA)) {
    return undefined
  }
  // The follow-up question does not enter the decision: an answer without a valid one keeps its level.
  const given = answers?.[REQUEST.followUp.key]
  const followUp = isChoice(given, FOLLOW) ? given : { choice: REQUEST.followUp.fresh.key, confidence: 0, probabilities: {} }

  return { level, followUp }
}

// Going back down at every new request rewrites the prompt cache, so within a conversation the model only moves up
// (core/levels.ts). Haiku needs a high confidence: a cheap verdict that is unsure lands one level higher.
export function decide(answer: Answer | undefined, current: Level | undefined): Level | undefined {
  if (!answer) {
    return current
  }

  return decideLevel(answer.level.choice as Level, answer.level.confidence, current, SETTINGS.classifier.haikuSure)
}
