import { expect, test } from 'claude-code/testing'

import { buildBody, decide, isSensitive, parseAnswer, redact } from './classify'

const pick = (choice: string, confidence: number) => ({ choice, confidence, probabilities: { [choice]: confidence } })
const answer = (level: string, kind = 'new', confidence = 1) => ({ level: pick(level, confidence), followUp: pick(kind, 1) })
// Assembled at run time so that secret scanners do not flag the sources.
const fakeKey = ['sk', 'proj', 'AbCdEf0123456789xyzXYZ'].join('-')
const fakeGit = ['ghp', '0123456789abcdefABCDEF'].join('_')
const fakeJwt = ['eyJhbGciOiJIUzI1', 'eyJzdWIiOiIxMjM0', 'SflKxwRJSMeKKF2QT4fw'].join('.')

test('inside a conversation the model never moves down, the effort can', () => {
  expect(decide(answer('sonnet'), 'max')).toBe('opus')
  expect(decide(answer('opus'), 'max')).toBe('opus')
  expect(decide(answer('haiku', 'new', 0.95), 'opus')).toBe('opus')
  expect(decide(answer('sonnet', 'continued'), 'opus')).toBe('opus')
})

test('it moves up when the request needs it', () => {
  expect(decide(answer('opus'), 'sonnet')).toBe('opus')
  expect(decide(answer('max', 'continued'), 'opus')).toBe('max')
})

test('a new conversation chooses freely', () => {
  expect(decide(answer('haiku', 'new', 0.95), undefined)).toBe('haiku')
  expect(decide(answer('sonnet'), undefined)).toBe('sonnet')
})

test('an unsure choice moves up one level, never to max', () => {
  expect(decide(answer('sonnet', 'new', 0.4), undefined)).toBe('opus')
  expect(decide(answer('haiku', 'new', 0.7), undefined)).toBe('sonnet')
  expect(decide(answer('max', 'new', 0.3), undefined)).toBe('opus')
  expect(decide(answer('opus', 'new', 0.3), undefined)).toBe('opus')
})

test('without an answer from the classifier, nothing changes', () => {
  expect(decide(undefined, 'sonnet')).toBe('sonnet')
  expect(decide(undefined, 'max')).toBe('max')
  expect(decide(undefined, undefined)).toBe(undefined)
})

test('secrets are masked before they leave', () => {
  expect(isSensitive('fix all of it, sudo password hunter2')).toBe(true)
  expect(isSensitive('add a favicon')).toBe(false)
  const sent = JSON.stringify(buildBody(`key ${fakeKey} and ${fakeGit}`, `token ${fakeJwt}`))
  expect(sent.includes('sk-proj')).toBe(false)
  expect(sent.includes('ghp_')).toBe(false)
  expect(sent.includes('eyJhbGci')).toBe(false)
  expect(redact('/srv/projects/website/demo')).toBe('/srv/projects/website/demo')
})

// Stands in for the engine: the classifier answers `choice`, and every model request is recorded.
async function wire($, on, first: string, key: string | undefined = 'test-key', ...later: string[]) {
  const choices = [first, ...later]
  const sent = []
  const fetched = []
  // The transcript: what the picker writes there when it closes (`picker`), a choice by default.
  const tx = { text: '{"type":"user"}\n', picker: 'Set model to `Opus 5.5` for this session only' }
  on('session.info', () => ({ value: { transcriptPath: '/t/s1.jsonl' } }))
  on('fs.read', () => ({ value: tx.text }))
  on('env.get', () => ({ value: key }))
  on('session.messages', () => ({ value: [] }))
  on('clock.sleep', () => new Promise(() => {}))
  on('http.fetch', ($, e) => {
    fetched.push(e)
    const choice = choices[Math.min(fetched.length - 1, choices.length - 1)]
    if (choice === 'down') {
      return { value: { status: 500, ok: false, headers: {}, text: '' } }
    }

    return {
      value: {
        status: 200,
        ok: true,
        headers: {},
        text: JSON.stringify({
          answers: {
            level: { choice, confidence: 1, probabilities: { [choice]: 1 } },
            followup: { choice: 'new', confidence: 1, probabilities: { new: 1 } },
          },
        }),
      },
    }
  })
  on('ui.status', () => ({ value: undefined }))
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

  return { sent, fetched, tx }
}

async function step($, extra = {}) {
  for await (const _ of $.turn.step({ turnId: 't1', index: 0, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, ...extra })) {
    // nothing to read
  }
}

const typed = (text: string) => ({ text, wait: false, origin: { kind: 'composer' } as const })

test('mid-session, with no mode chosen, routing stays off', async ($, on) => {
  const sent = []
  on('env.get', () => ({ value: 'test-key' }))
  on('ui.status', () => ({ value: undefined }))
  on('prompt.submit', ($, e) => ({ text: e.text }))
  on('turn.step', async function* ($, e) {
    sent.push(e)

    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('a simple prompt goes to Haiku at low effort', async ($, on) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('haiku')
  expect(sent[0].effort).toBe('low')
})

test('without the API key, the /model choice stays', async ($, on) => {
  const { sent } = await wire($, on, 'haiku', '')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('a prompt with a password goes to Opus and is not sent to the classifier', async ($, on) => {
  const { sent, fetched } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await $.prompt.submit(typed('merge into main and fix apache, sudo password: hunter2'))
  await step($)
  expect(fetched.length).toBe(1)
  expect(sent[0].model).toBe('opus')
})

test('/goal is classified on its text', async ($, on) => {
  const { sent, fetched } = await wire($, on, 'opus')
  await $.prompt.submit(typed('/goal redo the whole pricing page'))
  await step($)
  expect(fetched.length).toBe(1)
  expect(sent[0].model).toBe('opus')
  expect(sent[0].effort).toBe('medium')
})

test('subagent requests are left alone', async ($, on) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { agentId: 'a1' })
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('the engine fallback model is not overridden', async ($, on) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  await step($, { index: 1, model: 'claude-sonnet-5-5' })
  expect(sent[0].model).toBe('haiku')
  expect(sent[1].model).toBe('claude-sonnet-5-5')
})

test('/model on the already active model also turns routing off', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'haiku')
  await $.command.run({ command: 'model', args: 'opus' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('choosing in the /model picker turns routing off, even on the active model', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'haiku')
  await $.command.run({ command: 'model', args: '' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('Escape in the /model picker keeps routing', async ($: any, on: any) => {
  const { sent, tx } = await wire($, on, 'haiku')
  tx.picker = 'Kept model as `Opus 5.5`'
  await $.command.run({ command: 'model', args: '' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('haiku')
})

test('an effort changed by key between two turns turns routing off', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('haiku')
  await $.prompt.submit(typed('rename bar to baz'))
  await step($, { turnId: 't2', effort: 'high' })
  expect(sent[1].model).toBe('claude-opus-5-5')
})

test('/route auto after a manual effort change resumes and stays on', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  await $.command.run({ command: 'route', args: 'off' })
  await step($, { turnId: 't2', effort: 'high' })
  await $.command.run({ command: 'route', args: 'auto' })
  await $.prompt.submit(typed('rename bar to baz'))
  await step($, { turnId: 't3', effort: 'high' })
  expect(sent[2].model).toBe('haiku')
})

test('/model also drops a level forced with /route', async ($: any, on: any) => {
  const { sent } = await wire($, on, 'haiku')
  await $.command.run({ command: 'route', args: 'sonnet' })
  await $.command.run({ command: 'model', args: 'opus' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('a typed /model turns routing off', async ($, on) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit(typed('rename foo to bar'))
  await $.classic.PostModelSwitch({
    from_model: 'claude-opus-5-5',
    to_model: 'claude-sonnet-5-5',
    requested_model: 'sonnet',
    source: 'command',
    context_tokens: 0,
  })
  await step($, { model: 'claude-sonnet-5-5' })
  expect(sent[0].model).toBe('claude-sonnet-5-5')
})

test('a task notification is not classified', async ($, on) => {
  const { sent } = await wire($, on, 'haiku')
  await $.prompt.submit({ text: 'task done', wait: false, origin: { kind: 'task-notification' } })
  await step($)
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('a simple request after a heavy one stays on Opus', async ($, on) => {
  const { sent } = await wire($, on, 'opus', 'test-key', 'haiku')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('opus')
})

test('after /clear, the new conversation picks its own level', async ($, on) => {
  const { sent } = await wire($, on, 'opus', 'test-key', 'haiku')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.session.end({ reason: 'clear' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('haiku')
})

test('after /clear, a first turn without a verdict still sets the floor', async ($, on) => {
  const { sent } = await wire($, on, 'opus', 'test-key', 'down', 'haiku')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.session.end({ reason: 'clear' })
  await $.prompt.submit(typed('and the contact page'))
  await step($, { turnId: 't2' })
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { turnId: 't3' })
  expect(sent[1].model).toBe('opus')
  expect(sent[2].model).toBe('opus')
})

test('after a compaction the conversation goes on: no return to Haiku', async ($, on) => {
  const { sent } = await wire($, on, 'opus', 'test-key', 'haiku')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($)
  await $.session.compact({ trigger: 'auto', messages: [{ role: 'user', text: 'summary', toolUses: [] }] })
  await $.prompt.submit(typed('go'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('opus')
  expect(sent[1].effort).toBe('medium')
})

test('a reply without a valid follow-up keeps its level, an invented choice is refused', () => {
  const body = (level: string, followup: string) => ({
    answers: {
      level: { choice: level, confidence: 1, probabilities: {} },
      followup: { choice: followup, confidence: 1, probabilities: {} },
    },
  })
  expect(parseAnswer(body('sonnet', 'maybe'))?.level.choice).toBe('sonnet')
  expect(parseAnswer(body('constructor', 'new'))).toBe(undefined)
})

test('a first turn without a verdict: the model that answered is the floor', async ($, on) => {
  const { sent } = await wire($, on, 'down', 'test-key', 'haiku')
  await $.prompt.submit(typed('redo the whole pricing page'))
  await step($) // classifier down: the engine answers with Opus, the cache is warm on Opus
  await $.prompt.submit(typed('rename foo to bar'))
  await step($, { turnId: 't2' })
  expect(sent[1].model).toBe('opus')
})


// A session that really starts (session.start), without CLAUDE_ROUTE nor /route auto, the classifier answering haiku.
async function startFresh($, on, origin: string, cmdline = 'claude') {
  const sent = []
  on('fs.read', () => ({ value: cmdline.split(' ').join('\0') + '\0' }))
  on('env.get', ($, e) => ({ value: e.name === 'CLAUDE_ROUTE' ? undefined : 'test-key' }))
  on('state.get', () => ({ value: { value: undefined } }))
  on('state.set', () => ({ value: undefined }))
  on('command.register', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [] }))
  on('clock.sleep', () => new Promise(() => {}))
  on('http.fetch', () => ({
    value: {
      status: 200,
      ok: true,
      headers: {},
      text: JSON.stringify({
        answers: {
          level: { choice: 'haiku', confidence: 1, probabilities: { haiku: 1 } },
          followup: { choice: 'new', confidence: 1, probabilities: { new: 1 } },
        },
      }),
    },
  }))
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
  expect(sent[0].model).toBe('haiku')
})

test('claude -p without CLAUDE_ROUTE=auto is not routed', async ($, on) => {
  const sent = await startFresh($, on, 'sdk')
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('a session launched with --model starts without routing', async ($, on) => {
  const sent = await startFresh($, on, 'composer', 'claude --model sonnet')
  expect(sent[0].model).toBe('claude-opus-5-5')
})

test('--effort=high at launch also turns routing off', async ($, on) => {
  const sent = await startFresh($, on, 'composer', 'claude --effort=high')
  expect(sent[0].model).toBe('claude-opus-5-5')
})
