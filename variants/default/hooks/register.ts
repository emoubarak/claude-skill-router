import type { Register } from 'claude-code'

import { registerRouter } from './router-core'

// Everything specific to a variant lives in variant.ts and classify.ts; the shared state machine is router-core.ts (copied
// from core/ by tools/build.py). The engine reads `register` as a plain arrow function.
export const register: Register = on => registerRouter(on)
