// opencode 2 plugin: when you submit a prompt, ask prompt-router which skills fit and add its lines to the model's context.
// Install: copy or link into ~/.config/opencode/plugins/, with `prompt-router` on PATH (or PROMPT_ROUTER_BIN set).
// Hooks: https://opencode.ai/v2/docs/build/plugins ("prompt" to read what you typed, "context" to add to the request).
import { execFileSync } from "node:child_process";

export default {
  id: "prompt-router",
  async setup(ctx) {
    const pending = new Map();
    await ctx.session.hook("prompt", (event) => {
      pending.delete(event.sessionID);
      try {
        const out = execFileSync(process.env.PROMPT_ROUTER_BIN || "prompt-router", ["hook", "--harness", "opencode"], {
          input: JSON.stringify({ prompt: event.prompt?.text ?? "", cwd: process.cwd(), session_id: event.sessionID }),
          encoding: "utf-8",
          timeout: 5000,
        });
        if (out.trim()) pending.set(event.sessionID, JSON.parse(out).hookSpecificOutput.additionalContext);
      } catch {
        // fail open
      }
    });
    await ctx.session.hook("context", (event) => {
      const text = pending.get(event.sessionID);
      if (text) event.system.push({ type: "text", text });
    });
  },
};
