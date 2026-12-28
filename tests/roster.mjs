// Agent-selector roster logic (src/store/profile.ts), run against a stub SDK.
// Local agents come from the gateway's `profiles.list`; agents the union roster
// (`host.agents()`) lists on other connections are kept as disabled rows; a
// missing or failing door never empties the selector.
//
//   node tests/roster.mjs
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const esbuildPath = [
  join(root, 'tools/node_modules/esbuild/lib/main.js'),
  join(root, 'node_modules/esbuild/lib/main.js'),
  join(root, '../journey-starmap-plugin-deps/node_modules/esbuild/lib/main.js')
].find(existsSync)

assert.ok(esbuildPath, 'esbuild not found: run `npm ci --prefix tools`')
const { build } = await import(pathToFileURL(esbuildPath).href)

const outfile = join(mkdtempSync(join(tmpdir(), 'jsm-roster-')), 'roster.bundle.mjs')
await build({
  absWorkingDir: root,
  alias: {
    '@hermes/plugin-sdk': './tests/stub-sdk-roster.ts',
    '@/types/hermes': './src/types/hermes.ts',
    nanostores: './src/shims/nanostores.ts'
  },
  bundle: true,
  entryPoints: ['src/store/profile.ts'],
  format: 'esm',
  logLevel: 'silent',
  outfile,
  platform: 'node'
})

const store = await import(pathToFileURL(outfile).href)

const roster = connections => ({
  agents: connections.map(id => ({
    connectionId: id,
    connectionKind: id === 'local' ? 'local' : 'ssh',
    connectionLabel: id === 'local' ? 'This device' : id,
    handle: id === 'local' ? 'default' : `default-${id}`,
    profile: 'default'
  })),
  primaryConnectionId: 'local',
  sources: []
})

async function scenario(name, hostDoors, check) {
  globalThis.__rosterHost = hostDoors
  store.$profiles.set([])
  store.$remoteAgents.set([])
  await store.refreshProfiles()
  check(store.$profiles.get(), store.$remoteAgents.get())
  console.log(`ok - ${name}`)
}

const boxes = ['local', 'box-1', 'box-2', 'box-3', 'box-4', 'box-5', 'box-6', 'box-7', 'box-8']

await scenario(
  'one local agent + eight on other machines',
  {
    activeConnectionId: () => null,
    agents: async () => roster(boxes),
    request: async method => (method === 'profiles.list' ? { profiles: [{ name: 'default' }] } : {})
  },
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default'])
    assert.equal(remote.length, 8)
    assert.deepEqual(remote.map(a => a.connectionId), boxes.slice(1))
    assert.ok(remote.every(a => a.profile === 'default' && a.connectionLabel.startsWith('box-')))
  }
)

await scenario(
  'several local profiles, no other machines',
  {
    activeConnectionId: () => null,
    agents: async () => roster(['local']),
    request: async () => ({ profiles: [{ name: 'default' }, { name: 'research', display_name: 'Research' }] })
  },
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default', 'research'])
    assert.equal(store.profileLabel(local[1]), 'Research')
    assert.equal(remote.length, 0)
  }
)

await scenario(
  'active gateway is a registered remote: its rows stay local, the rest are remote',
  {
    activeConnectionId: () => 'box-2',
    agents: async () => roster(['local', 'box-2']),
    request: async () => ({ profiles: [{ name: 'default' }] })
  },
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default'])
    assert.deepEqual(remote.map(a => a.connectionId), ['local'])
  }
)

store.syncProfileState('default')
await scenario(
  'profiles.list fails: the active profile is still listed',
  {
    agents: async () => roster(boxes),
    request: async () => {
      throw new Error('gateway not connected')
    }
  },
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default'])
    assert.equal(remote.length, 8)
  }
)

await scenario(
  'older Desktop without host.agents or host.request',
  {},
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default'])
    assert.equal(remote.length, 0)
  }
)

const started = Date.now()
await scenario(
  'a stalled roster read gives up instead of hanging the selector',
  {
    agents: () => new Promise(() => {}),
    request: () => new Promise(() => {})
  },
  (local, remote) => {
    assert.deepEqual(local.map(p => p.name), ['default'])
    assert.equal(remote.length, 0)
    assert.ok(Date.now() - started < 12_000, 'the timeout fallback took too long')
  }
)

console.log('ROSTER OK')
