import { LEVELS, familyOf } from './classify'
import type { Effort, Level } from './classify'
import { prepare, step } from './turn'
import { classifyPrompt, config } from './variant'

// The state machine shared by every router variant: commands, session lifecycle, the "model only moves up" rule, the status line.
// What differs lives in the variant: how a prompt is classified, the model table, the wording, whether the chosen mode is
// kept in $.store, the extra rule for prompts carrying a password.
export type RouterConfig<V> = {
  modes: readonly string[]
  autoModes: readonly string[] // modes in which prompts are classified
  people: readonly string[] // prompt origins that are classified
  routes: Record<Level, { model: string; effort: Effort }>
  persistMode?: boolean // keep the chosen mode in $.store: `/route auto` stays on in the next sessions
  defaultMode?: string // mode of a session started without CLAUDE_ROUTE nor a kept mode (otherwise 'off')
  envOnly?: readonly string[] // prompt origins classified only when the session was started with CLAUDE_ROUTE=auto
  decide: (verdict: V | undefined, current: Level | undefined) => Level | undefined
  sourceOf?: (verdict: V | undefined) => string | undefined
  sensitive?: (prompt: string) => boolean // forces Opus without classifying
  // Optional, for a variant whose levels come from outside (with its own turn.ts).
  order?: () => readonly string[] // level names, weakest first
  familyOf?: (model: string | undefined) => Level | undefined
  text: {
    description: string
    argumentHint: string
    status: (s: { mode: string; level: Level; effort: Effort; source?: string; answered?: string }) => string
    current: (mode: string, route: Level | undefined) => string
    unknown: (wanted: string, modes: readonly string[]) => string
    set: (mode: string) => string
    offAfterModel: string
    offAfterEffort: string
    offAtLaunch: string
    turn: (model: string, effort: Effort) => string
  }
}

// The engine reads state references statically: the plugin name must be a string literal in this file, so the build writes it
// in, from the name in the variant's plugin.json.
const ROUTING = { plugin: '@@PLUGIN@@', key: 'routing' } as const

// The variant's data (variant.ts); how a prompt is classified is its exported function `classifyPrompt` (the engine only
// follows `$` into functions declared in the module's own files, so it is imported, not stored in the config).
const cfg: RouterConfig<any> = config
const auto = (m: string) => cfg.autoModes.includes(m)

let mode = 'off'
let route: Level | undefined
let pinned: { turnId: string; level: Level; engineModel: string } | undefined
let answered: string | undefined
// True at the start of a conversation (start, /clear, resume; not a compaction): the next prompt picks its level freely,
// since the cache has to be written again anyway.
let fresh = true
// The family of the model that answered the first turn when no level was chosen for it: a floor for later verdicts,
// never applied by itself (the engine's own choice stands until a verdict is taken).
let floor: Level | undefined
let asked = 0
let note: string | undefined
let lastModel: string | undefined
let lastSource: string | undefined
// The session's own effort at the last main-thread turn (the router's per-turn effort never changes it): a different one
// at the next turn is a change by hand (shift+up/down, ctrl+x =/-, the effort slider) that sent no command.
let sessionEffort: { model: string; effort: string } | undefined
let appliedEffort: string | undefined
// A /model or /effort opened without an argument, whose outcome the transcript tells once the picker has closed.
let pick: { kind: 'model' | 'effort'; from: number } | undefined

// What the picker printed when it closed: a choice ("Set model to", "Set effort level to") or an Escape ("Kept … as").
const PICKED = { model: 'Set model to ', effort: 'Set effort level to ' } as const
const KEPT = { model: 'Kept model as ', effort: 'Kept effort level as ' } as const

async function transcript($: any): Promise<string | undefined> {
  try {
    const { transcriptPath } = await $.session.info()
    return transcriptPath ? await $.fs.read(transcriptPath) : undefined
  } catch {
    return undefined
  }
}

// The picker's outcome, read in the transcript after the point where it opened: 'picked', 'kept', or undefined (not written yet).
async function pickOutcome($: any): Promise<'picked' | 'kept' | undefined> {
  if (!pick) {
    return undefined
  }
  const text = await transcript($)
  if (text === undefined) {
    return 'picked' // no transcript to read: opening the picker counts as choosing by hand
  }
  const after = text.slice(pick.from)
  const picked = after.lastIndexOf(PICKED[pick.kind])
  const kept = after.lastIndexOf(KEPT[pick.kind])
  if (picked < 0 && kept < 0) {
    return undefined
  }
  return picked > kept ? 'picked' : 'kept'
}

// Settles a pending picker: a choice turns routing off, an Escape leaves it as it was. `final`: still unwritten counts as a choice.
async function settlePick($: any, final: boolean) {
  if (!pick) {
    return
  }
  const outcome = (await pickOutcome($)) ?? (final ? 'picked' : undefined)
  if (!outcome) {
    return
  }
  const kind = pick.kind
  pick = undefined
  if (outcome === 'picked' && mode !== 'off') {
    await turnOff($, kind === 'model' ? cfg.text.offAfterModel : cfg.text.offAfterEffort)
  }
}

// A session launched with --model or --effort has its model chosen by hand: it starts without routing.
async function launchedWithChoice($: any): Promise<boolean> {
  try {
    const argv = (await $.fs.read('/proc/self/cmdline')).split('\0')
    return argv.some((a: string) => /^--(model|effort)(=|$)/.test(a))
  } catch {
    return false
  }
}

const levelNow = () => (auto(mode) ? route : mode === 'off' ? undefined : (mode as Level))

// mode, route and fresh also live in $.state: a reload of the plugin resets the module's variables, and starting
// again from no level would move down in the middle of a conversation.
async function persist($: any) {
  await $.state.set(ROUTING, { mode, route: route ?? null, fresh })
}

// The model shown is the one the API says it used, not only the one the router asked for.
function show($: any) {
  if (note) {
    $.ui.status(note)
    return
  }
  const level = levelNow()
  $.ui.status(
    level
      ? cfg.text.status({ mode, level, effort: appliedEffort ?? cfg.routes[level]?.effort, source: auto(mode) ? lastSource : undefined, answered })
      : undefined,
  )
}

// A /model or /effort typed by hand wins: routing turns off until the next /route auto, in later sessions too.
async function turnOff($: any, why: string) {
  mode = 'off'
  note = why
  await persist($)
  if (cfg.persistMode) {
    await $.store.set('mode', 'off') // "until /route auto" holds across sessions too
  }
  show($)
}

async function manual($: any, e: any, next: any, kind: 'model' | 'effort') {
  if (mode === 'off') {
    return next(e)
  }
  if (e.args.trim()) {
    await turnOff($, kind === 'model' ? cfg.text.offAfterModel : cfg.text.offAfterEffort)
    return next(e)
  }
  pick = { kind, from: (await transcript($))?.length ?? 0 }
  const done = await next(e)
  // The picker's line reaches the transcript just after it closes.
  for (let i = 0; i < 4 && pick; i++) {
    await settlePick($, false)
    if (pick) {
      await $.clock.sleep(250)
    }
  }
  return done
}

export function registerRouter(on: any): void {
  {
    on('session.start', async ($, e, next) => {
      await prepare($)
      await $.command.register({
        name: 'route',
        description: cfg.text.description,
        argumentHint: cfg.text.argumentHint,
        immediate: true,
      })
      const { value } = await $.state.get(ROUTING)
      if (value) {
        mode = value.mode
        route = value.route ?? undefined
        fresh = value.fresh
      } else {
        // A session started with CLAUDE_ROUTE=auto (a launcher or script can set it) starts with routing on;
        // without the variable it takes the mode kept in the store, else the variant's default mode, else stays off.
        const env = (((await $.env.get('CLAUDE_ROUTE')) ?? '') as string).trim().toLowerCase()
        const saved = cfg.persistMode ? String((await $.store.get('mode')) ?? '') : ''
        if (!cfg.modes.includes(env) && (await launchedWithChoice($))) {
          mode = 'off'
          note = cfg.text.offAtLaunch
          await persist($)
        } else {
          const wanted = cfg.modes.includes(env) ? env : cfg.modes.includes(saved) ? saved : (cfg.defaultMode ?? '')
          if (cfg.modes.includes(wanted)) {
            mode = wanted
            await persist($)
          }
        }
      }
      show($)

      return next(e)
    })

    on('command.run', { command: 'route' }, async ($, e) => {
      await prepare($)
      const wanted = e.args.trim().toLowerCase()
      if (!wanted) {
        return { text: cfg.text.current(mode, route) }
      }
      if (!cfg.modes.includes(wanted)) {
        return { text: cfg.text.unknown(wanted, cfg.modes) }
      }
      mode = wanted
      note = undefined
      pick = undefined
      sessionEffort = undefined // an effort set by hand while routing was off is not a reason to turn it off again
      await persist($)
      if (cfg.persistMode) {
        await $.store.set('mode', mode)
      }
      show($)

      return { text: cfg.text.set(mode) }
    })

    on('session.end', async ($, e, next) => {
      if (e.reason === 'clear' || e.reason === 'resume') {
        fresh = true
        floor = undefined
        await persist($)
      }

      return next(e)
    })

    // A compaction does not start a new conversation: the summary carries the same work on, and a short prompt right after it
    // ("go", "continue") read without the history used to fall to Haiku low. The level reached before it stays the floor.

    on('classic.PostModelSwitch', async ($, e, next) => {
      if (mode !== 'off' && (e.source === 'command' || e.source === 'picker')) {
        await turnOff($, cfg.text.offAfterModel)
      }

      return next(e)
    })

    // The engine sends PostModelSwitch only when the session model really changes (the picker too: choosing the model the
    // session is already on sends nothing). The router moves each turn without touching the session model, so picking Opus
    // on a session already on Opus would leave routing on: the command itself decides. With a name typed, it turns routing
    // off at once; opened as a picker, what the picker printed when it closed decides (a choice turns it off, Escape keeps
    // it). A forced /route level too. Alt+P reaches here once bound to `command:model` (~/.claude/keybindings.json).
    on('command.run', { command: 'model' }, async ($, e, next) => manual($, e, next, 'model'))
    on('command.run', { command: 'effort' }, async ($, e, next) => manual($, e, next, 'effort'))

    on('prompt.submit', async ($, e, next) => {
      await settlePick($, true)
      const text = e.text.trimStart()
      const prompt = text.startsWith('/goal ') ? text.slice(6) : text
      const isCommand = prompt.startsWith('/') || prompt.startsWith('!')
      if (!auto(mode) || !cfg.people.includes(e.origin.kind) || isCommand) {
        return next(e)
      }
      if (cfg.envOnly?.includes(e.origin.kind)) {
        const env = (((await $.env.get('CLAUDE_ROUTE')) ?? '') as string).trim().toLowerCase()
        if (!auto(env)) {
          return next(e)
        }
      }
      // A password given announces almost always system work (sudo, a VPS, an install): Opus, nothing sent out.
      if (cfg.sensitive?.(prompt)) {
        asked++
        note = undefined
        route = route === 'max' ? 'max' : 'opus'
        fresh = false
        await persist($)
        show($)

        return next(e)
      }
      await prepare($)
      // Two prompts close together: only the answer to the last one counts.
      const ticket = ++asked
      const { verdict, note: classifierNote } = await classifyPrompt($, prompt, mode, fresh ? undefined : (route ?? floor))
      note = classifierNote
      if (ticket !== asked) {
        return next(e)
      }
      const level = cfg.decide(verdict, fresh ? undefined : (route ?? floor))
      if (level) {
        route = level
        lastSource = cfg.sourceOf?.(verdict) ?? lastSource
        fresh = false
        await persist($)
      }
      // A prompt slipped into a running turn can move it up, never down.
      if (route && e.turnId && pinned?.turnId === e.turnId && (cfg.order?.() ?? LEVELS).indexOf(route) > (cfg.order?.() ?? LEVELS).indexOf(pinned.level)) {
        pinned = { ...pinned, level: route }
      }
      show($)

      return next(e)
    })

    on('turn.step', async function* ($, e, next) {
      // The main thread's first step writes the cache whatever the model: the conversation is no longer new, even if
      // no level was chosen or the prompt was a command.
      if (fresh && e.agentId === undefined) {
        fresh = false
        // No level was chosen for this first turn (routing off, a slow classifier, a command): the cache is warm on the
        // model that actually answered, so later verdicts must not go below it.
        floor ??= (cfg.familyOf ?? familyOf)(e.model)
        await persist($)
      }
      // The session's effort moved between two turns on the same model: changed by hand without a command.
      if (e.agentId === undefined && pinned?.turnId !== e.turnId) {
        if (mode !== 'off' && sessionEffort && sessionEffort.model === e.model && sessionEffort.effort !== e.effort) {
          await turnOff($, cfg.text.offAfterEffort)
        }
        sessionEffort = { model: e.model, effort: e.effort }
      }
      const level = levelNow()
      if (!level || e.agentId !== undefined) {
        return yield* next(e)
      }
      // A turn keeps its level from start to end; if the engine switches model during the turn (a fallback after a
      // refusal or an overload), let it.
      if (pinned?.turnId !== e.turnId) {
        pinned = { turnId: e.turnId, level, engineModel: e.model }
      }
      if (e.model !== pinned.engineModel) {
        return yield* next(e)
      }
      const target = await step($, { level: pinned.level, model: e.model, effort: e.effort, forced: !auto(mode) })
      if (!target) {
        return yield* next(e)
      }
      const { model, effort } = target
      appliedEffort = effort
      const result = yield* next(effort ? { ...e, model, effort } : { ...e, model })
      const usage = result.usage
      lastModel = usage?.model ?? lastModel
      if (usage?.model && usage.model !== answered) {
        answered = usage.model
        show($)
      }

      return result
    })

    // The model shown is the one the API announces (usage.model). The effort is only the one asked for: the `effort`
    // field of the classic hooks stays the session's, whatever is asked, so it proves nothing.
    on('turn.complete', async ($, e, next) => {
      const done = await next(e)
      const level = levelNow()
      if (!level || e.agentId !== undefined || !lastModel) {
        return done
      }

      return { text: cfg.text.turn(lastModel, (appliedEffort ?? cfg.routes[level]?.effort) as Effort) }
    })
  }
}
