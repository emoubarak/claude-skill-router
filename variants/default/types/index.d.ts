export type Routing = {
  mode: 'auto' | 'off' | 'haiku' | 'sonnet' | 'opus' | 'max'
  route: 'haiku' | 'sonnet' | 'opus' | 'max' | null
  fresh: boolean
}

declare module 'claude-code' {
  interface PluginState {
    'prompt-router-models': { routing: Routing }
  }
}
