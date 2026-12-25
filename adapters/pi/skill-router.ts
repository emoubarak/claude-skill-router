// pi extension: before each run you start, ask skill-router which skills fit and add its lines to the context.
// Install: copy or link into ~/.pi/agent/extensions/, with `skill-router` on PATH (or SKILL_ROUTER_BIN set).
import { execFileSync } from 'node:child_process'

export default function (pi: any) {
  pi.on('before_agent_start', async (event: any, ctx: any) => {
    if (event.messageType && event.messageType !== 'user') return
    try {
      const out = execFileSync(process.env.SKILL_ROUTER_BIN || 'skill-router', ['hook', '--harness', 'pi'], {
        input: JSON.stringify({ prompt: event.prompt, cwd: ctx.cwd, session_id: ctx.sessionManager?.getSessionId?.() }),
        encoding: 'utf-8',
        timeout: 5000,
      })
      if (!out.trim()) return
      const content = JSON.parse(out).hookSpecificOutput.additionalContext
      return { message: { customType: 'skill-router', content, display: false } }
    } catch {
      return // fail open
    }
  })
}
