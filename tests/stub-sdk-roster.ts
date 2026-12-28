// SDK stub for tests/roster.mjs: the real atom stub plus a `host` whose doors each
// scenario swaps in through globalThis.__rosterHost.
export { atom, computed } from './stub-sdk'

export const host: Record<string, any> = new Proxy(
  {},
  { get: (_target, key) => ((globalThis as any).__rosterHost ?? {})[key as string] }
)
