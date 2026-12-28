// Profile state for the star map. The app's profile store is not a plugin door;
// the SDK's gateway RPC is: `host.request('profiles.list')` lists the profiles the
// map's backend can read (this gateway's), and `host.agents()` lists the union
// roster across every registered connection, so agents on other machines can be
// shown with the reason they cannot be mapped instead of silently missing.
import { host } from '@hermes/plugin-sdk'
import { atom } from 'nanostores'

import type { ProfileInfo } from '@/types/hermes'

/** One roster agent the map cannot read: it lives on another connection. */
export interface RemoteAgent {
  connectionId: string
  connectionLabel: string
  handle: string
  profile: string
  /** False when that source lists the agent but does not serve it. */
  reachable?: boolean
}

export const $profiles = atom<ProfileInfo[]>([])
export const $remoteAgents = atom<RemoteAgent[]>([])
export const $activeProfile = atom<string>('default')
/** Alias used by the feature's "drop per-profile state on switch" hook. */
export const $activeGatewayProfile = atom<string>('default')

// A stalled profiles.list (state.db write lock, a slow source) must not leave the
// selector waiting forever; the active profile is the fallback row.
const ROSTER_TIMEOUT_MS = 8000

export function normalizeProfileKey(name?: null | string): string {
  return (name ?? '').trim() || 'default'
}

export function profileLabel(profile: ProfileInfo): string {
  return String(profile.label ?? profile.display_name ?? profile.name ?? profile.key ?? 'default')
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('timed out')), ms)

    promise.then(
      value => {
        clearTimeout(timer)
        resolve(value)
      },
      error => {
        clearTimeout(timer)
        reject(error)
      }
    )
  })
}

async function readLocalProfiles(): Promise<ProfileInfo[]> {
  const request = (host as any).request

  if (typeof request !== 'function') {
    return []
  }

  const result = await withTimeout<any>(request('profiles.list', {}, ROSTER_TIMEOUT_MS), ROSTER_TIMEOUT_MS)
  const rows = Array.isArray(result?.profiles) ? result.profiles : []

  return rows.filter((row: any) => row && typeof row.name === 'string' && row.name.trim())
}

async function readRemoteAgents(): Promise<RemoteAgent[]> {
  const agents = (host as any).agents

  if (typeof agents !== 'function') {
    return []
  }

  const roster = await withTimeout<any>(agents(), ROSTER_TIMEOUT_MS)
  const rows = Array.isArray(roster?.agents) ? roster.agents : []
  // The active gateway's own agents are already the local rows; every other
  // source is another machine whose files this backend cannot read.
  const active = String((host as any).activeConnectionId?.() || roster?.primaryConnectionId || 'local')

  return rows
    .filter((row: any) => row && String(row.connectionId || '') !== active)
    .map((row: any) => ({
      connectionId: String(row.connectionId || ''),
      connectionLabel: String(row.connectionLabel || row.connectionId || ''),
      handle: String(row.handle || row.profile || ''),
      profile: String(row.profile || 'default'),
      reachable: row.reachable
    }))
}

export async function refreshProfiles(): Promise<void> {
  const [local, remote] = await Promise.allSettled([readLocalProfiles(), readRemoteAgents()])
  const localRows = local.status === 'fulfilled' ? local.value : []

  // Never an empty selector: without a roster answer, the active profile is
  // still a real, mappable agent.
  $profiles.set(localRows.length ? localRows : [{ name: $activeProfile.get() } as ProfileInfo])
  $remoteAgents.set(remote.status === 'fulfilled' ? remote.value : [])
}

/** Fresh chat draft in the active profile (conclusion "start a conversation"). */
export function requestFreshSession(): void {
  try {
    ;(host as any).newChat?.()
  } catch {
    /* older build: the caller falls back to the active chat */
  }
}

export function syncProfileState(profile: string | null | undefined): void {
  const key = normalizeProfileKey(profile)
  $activeProfile.set(key)
  $activeGatewayProfile.set(key)
}
