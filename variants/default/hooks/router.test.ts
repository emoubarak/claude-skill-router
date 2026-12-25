import { expect, test } from 'claude-code/testing'

// The prompt-router command is stubbed: its own rules are tested in tests/test_core.py. The stub answers like a config
// with four levels and applies the floor the same way, on model names that exist nowhere.
const LEVELS = [
  { name: 'light', model: 'm-small', effort: 'low' },
  { name: 'standard', model: 'm-mid', effort: 'medium' },
  { name: 'deep', model: 'm-big', effort: 'medium' },
  { name: 'max', model: 'm-big', effort: 'xhigh' },
]
const RANK = { light: 0, standard: 1, deep: 2, max: 2 }
const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']

function command(argv: string[], stdin: string, choose: (asked: any) => string | null) {
  const at = argv.findIndex(a => a === 'levels' || a === 'classify' || a === 'apply')
  const [verb, rest] = [argv[at], argv.slice(at + 1)]
  if (verb === 'levels') {
    return LEVELS
  }
  if (verb === 'classify') {
    const asked = JSON.parse(stdin)
    return { level: choose(asked) ?? asked.current, source: 'rules', note: null }
  }
  const option = (name: string) => (rest.includes(name) ? rest[rest.indexOf(name) + 1] : undefined)
  const level = LEVELS.find(l => l.name === option('--level'))!
  const model = option('--model')!
  const effort = option('--effort')
  if (rest.includes('--forced')) {
    return { model: level.model, effort: level.effort, warnings: [] }
  }
  const held = LEVELS.find(l => l.model === model)
  if (!held) {
    return { model, effort, warnings: [`${model} is not placed`] }
  }
  return {
    model: RANK[level.name] > RANK[held.name] ? level.model : model,
    effort: EFFORTS.indexOf(level.effort) >= EFFORTS.indexOf(effort ?? 'low') ? level.effort : effort,
    warnings: [],
  }
}

const answer = (value: unknown) => ({ value: { exitCode: 0, stdout: JSON.stringify(value), stderr: '' } })

// Stands in for the engine: the command answers `choice`, and every model request is recorded.
async function wire($, on, first: string, ...later: string[]) {
  const choices = [first, ...later]
  const sent = []
  const asked = []
  const toasts = []
  // The transcript: what the picker writes there when it closes (`picker`), a choice by default.
  const tx = { text: '{"type":"user"}\n', picker: 'Set model to `m-big` for this session only' }
  on('session.info', () => ({ value: { transcriptPath: '/t/s1.jsonl' } }))
  on('fs.read', () => ({ value: tx.text }))
  on('env.get', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [] }))
  on('clock.sleep', () => new Promise(() => {}))
  on('process.run', ($, e) =>
    answer(
      command([...e.argv], e.init?.stdin ?? e.stdin ?? '', request => {
        asked.push(request)
        const choice = choices[Math.min(asked.length - 1, choices.length - 1)]
        return choice === 'down' ? null : choice
      }),
    ),
  )
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', ($, e) => {
    toasts.push(e)
    return { value: undefined }
  })
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('classic.PostModelSwitch', () => ({}))
  on('session.end', () => ({ sessionId: 's1' }))
  on('session.compact', ($, e) => ({ messages: e.messages }))
  on('command.run', { command: 'model' }, ($, e) => {
    if (!e.args.trim()) {
      tx.text += `{"content":"<local-command-stdout>${tx.picker}</local-command-stdout>"}\n`
    }
    return {}
  })
  on('turn.step', async function* ($, e) {
    sent.push(e)

    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  // Without session.start routing stays off: these tests turn it on as /route auto would.
  await $.command.run({ command: 'route', args: 'auto' })

  return { sent, asked, toasts, tx }
}

async function step($, extra = {}) {
  for await (const _ of $.turn.step({ turnId: 't1', index: 0, model: 'm-small', effort: 'low', messageCount: 1, ...extra })) {
    // nothing to read
  }
}

const typed = (text: string) => ({ text, wait: false, origin: { kind: 'composer' } as const })

test('mid-session, with no mode chosen, routing stays off', async ($, on) => {
  const sent = []
  on('env.get', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('turn.step', async function* ($, e) {
    sent.push(e)

    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
})

test('a demanding prompt moves up to the model of its level', async ($, on) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-big')
})

test('without a verdict, the session stays as it is', async ($, on) => {
  const { sent } = await wire($, on, 'down')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
  expect(sent[0].effort).toBe('low')
})

test('a session on a stronger model than the level is never moved down', async ($, on) => {
  const { sent } = await wire($, on, 'light')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { model: 'm-big', effort: 'high' })
  expect(sent[0].model).toBe('m-big')
  expect(sent[0].effort).toBe('high')
})

test('a model the config does not place is left alone, and reported once', async ($, on) => {
  const { sent, toasts } = await wire($, on, 'deep')
  await $.prompt.submit(typed('redo it all'))
  await step($, { model: 'm-unheard-of' })
  await step($, { model: 'm-unheard-of', index: 1 })
  expect(sent[0].model).toBe('m-unheard-of')
  expect(sent[1].model).toBe('m-unheard-of')
  expect(toasts.length).toBe(1)
})

test('/route <level> is your own pick: it can go lower', async ($, on) => {
  const { sent } = await wire($, on, 'deep')
  await $.command.run({ command: 'route', args: 'light' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { model: 'm-big' })
  expect(sent[0].model).toBe('m-small')
})

test('a failing command leaves the turn alone', async ($, on) => {
  on('env.get', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [] }))
  on('process.run', () => ({ value: { exitCode: 2, stdout: '', stderr: 'prompt-router: no [[levels]]' } }))
  on('prompt.submit', ($, e) => ({ text: e.text }))
  const sent = []
  on('turn.step', async function* ($, e) {
    sent.push(e)

    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  await $.command.run({ command: 'route', args: 'auto' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
})

test('/goal is classified on its text', async ($, on) => {
  const { sent, asked } = await wire($, on, 'deep')
  await $.prompt.submit(typed('/goal redo the whole pricing page'))
  await step($)
  expect(asked.length).toBe(1)
  expect(asked[0].prompt).toBe('redo the whole pricing page')
  expect(sent[0].model).toBe('m-big')
  expect(sent[0].effort).toBe('medium')
})

test('subagent requests are left alone', async ($, on) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { agentId: 'a1' })
  expect(sent[0].model).toBe('m-small')
})

test('the engine fallback model is not overridden', async ($, on) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await step($, { index: 1, model: 'm-mid' })
  expect(sent[0].model).toBe('m-big')
  expect(sent[1].model).toBe('m-mid')
})

test('/model on the already active model also turns routing off', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'deep')
  await $.command.run({ command: 'model', args: 'm-small' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
})

test('choosing in the /model picker turns routing off, even on the active model', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'deep')
  await $.command.run({ command: 'model', args: '' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
})

test('Escape in the /model picker keeps routing', async ($: any, on: any) => {
  const { sent, tx } = await wire($, on, 'deep')
  tx.picker = 'Kept model as `m-small`'
  await $.command.run({ command: 'model', args: '' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-big')
})

test('an effort changed by key between two turns turns routing off', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-big')
  await $.prompt.submit(typed('rename bar to baz'))
  await step($, { turnId: 't2', effort: 'high' })
  expect(sent[1].model).toBe('m-small')
})

test('/route auto after a manual effort change resumes and stays on', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  await $.command.run({ command: 'route', args: 'off' })
  await step($, { turnId: 't2', effort: 'high' })
  await $.command.run({ command: 'route', args: 'auto' })
  await $.prompt.submit(typed('rename bar to baz'))
  await step($, { turnId: 't3', effort: 'high' })
  expect(sent[2].model).toBe('m-big')
})

test('/model also drops a level forced with /route', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'deep')
  await $.command.run({ command: 'route', args: 'standard' })
  await $.command.run({ command: 'model', args: 'm-small' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('m-small')
})

test('a typed /model turns routing off', async ($, on) => {
  const { sent } = await wire($, on, 'deep')
  await $.prompt.submit(typed('rename foo to bar'))
  await $.classic.PostModelSwitch({
    from_model: 'm-small',
    to_model: 'm-mid',
    requested_model: 'm-mid',
    source: 'command',
    context_tokens: 0,
  })
  await step($, { model: 'm-mid' })
  expect(sent[0].model).toBe('m-mid')
})

test('a task notification is not classified', async ($, on) => {
  const { sent, asked } = await wire($, on, 'deep')
  await $.prompt.submit({ text: 'task done', wait: false, origin: { kind: 'task-notification' } })
  await step($)
  expect(asked.length).toBe(0)
  expect(sent[0].model).toBe('m-small')
})

test('a follow-up without a new verdict keeps the level reached', async ($, on) => {
  const { sent } = await wire($, on, 'deep', 'down')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.prompt.submit(typed('go'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('m-big')
})

test('after /clear, no level is carried over to the command', async ($, on) => {
  const { asked } = await wire($, on, 'deep', 'light')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.prompt.submit(typed('and the footer'))
  await $.session.end({ reason: 'clear' })
  await $.prompt.submit(typed('rename foo to bar'))
  expect(asked[1].current).toBe('deep')
  expect(asked[2].current).toBe(null)
})

test('after a compaction the conversation goes on', async ($, on) => {
  const { sent } = await wire($, on, 'deep', 'down')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.session.compact({ trigger: 'auto', messages: [{ role: 'user', text: 'summary', toolUses: [] }] })
  await $.prompt.submit(typed('go'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('m-big')
})

// A session that really starts (session.start), without CLAUDE_ROUTE nor /route auto, the command answering deep.
async function startFresh($, on, origin: string, cmdline = 'claude') {
  const sent = []
  on('fs.read', () => ({ value: cmdline.split(' ').join('\0') + '\0' }))
  on('env.get', ($, e) => ({ value: e.name === 'CLAUDE_ROUTE' ? undefined : '' }))
  on('state.get', () => ({ value: { value: undefined } }))
  on('state.set', () => ({ value: undefined }))
  on('command.register', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [] }))
  on('clock.sleep', () => new Promise(() => {}))
  on('process.run', ($, e) => answer(command([...e.argv], e.init?.stdin ?? e.stdin ?? '', () => 'deep')))
  on('ui.toast', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('session.start', ($, e) => e)
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('turn.step', async function* ($, e) {
    sent.push(e)

    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  await $.session.start({ sessionId: 's1', source: 'startup', cwd: '/tmp' })
  await $.prompt.submit({ text: 'rename foo to bar', wait: false, origin: { kind: origin } as any })
  await step($)

  return sent
}

test('a new session starts routed without /route auto', async ($, on) => {
  const sent = await startFresh($, on, 'composer')
  expect(sent[0].model).toBe('m-big')
})

test('claude -p without CLAUDE_ROUTE=auto is not routed', async ($, on) => {
  const sent = await startFresh($, on, 'sdk')
  expect(sent[0].model).toBe('m-small')
})

test('a session launched with --model starts without routing', async ($, on) => {
  const sent = await startFresh($, on, 'composer', 'claude --model m-small')
  expect(sent[0].model).toBe('m-small')
})

test('--effort=high at launch also turns routing off', async ($, on) => {
  const sent = await startFresh($, on, 'composer', 'claude --effort=high')
  expect(sent[0].model).toBe('m-small')
})
