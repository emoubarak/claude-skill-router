// The Claude Code adapter's side of the prompt-router command: everything about levels, models and classifiers lives in
// the command and its config.toml. Everything set here comes from SETTINGS, written in by tools/build.py.

// @@SETTINGS@@
// The fixed ladder below is what variants without their own config use; this one replaces it (variant.ts).
// @@LEVELS@@

export async function router($: any, args: string[], stdin?: string): Promise<any> {
  const argv = [...SETTINGS.command, ...(SETTINGS.config ? ['--config', SETTINGS.config] : []), ...args]
  try {
    const done = await $.process.run(argv, { stdin: stdin ?? '', timeoutMs: SETTINGS.timeoutMs })
    if (done.exitCode !== 0) {
      return { error: String(done.stderr).trim().replace(/^prompt-router: /, '') }
    }

    return { data: JSON.parse(done.stdout) }
  } catch (error) {
    return { error: `prompt-router could not run (${(error as Error)?.message ?? 'no answer'})` }
  }
}
