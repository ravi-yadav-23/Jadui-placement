/**
 * The one way the frontend calls the FastAPI backend.
 *
 * - Calls the backend directly (no Next.js proxy routes in between).
 * - Attaches the Supabase access token as `Authorization: Bearer ...`; on a 401 it refreshes the token once and
 *   retries, and signs out if that fails too (the app shell then sends the user to sign-in).
 * - Turns every failure into an ApiError with a message a student can act on: the backend's error shape
 *   `{ error: { code, message } }`, FastAPI's `{ detail }`, an HTML error page from the host, a timeout or no network.
 */
import { DEMO_READ_ONLY, demoToken, endDemo, hasDemoSession } from '@/lib/demo'
import { E2E_TOKEN, supabase } from '@/lib/supabase'

export const BASE_URL = (process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000').replace(/\/$/, '')
const TIMEOUT_MS = 90_000   // a free Render instance takes up to ~60 s to wake; LLM calls take up to ~30 s

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message)
  }

  /** Worth trying again later: no connection, a timeout, a busy or restarting server. */
  get retryable(): boolean {
    return this.status === 0 || this.status === 429 || this.status >= 500
  }
}

async function accessToken(forceRefresh = false): Promise<string | null> {
  if (E2E_TOKEN && !hasDemoSession()) return E2E_TOKEN   // Playwright run only (see lib/supabase.ts)
  if (hasDemoSession()) return demoToken(forceRefresh)   // the read-only demo account (lib/demo.ts)
  if (!supabase) return null
  try {
    if (forceRefresh) {
      const { data } = await supabase.auth.refreshSession()
      return data.session?.access_token ?? null
    }
    const { data } = await supabase.auth.getSession()
    return data.session?.access_token ?? null
  } catch {
    return null
  }
}

const STATUS_MESSAGES: Record<number, string> = {
  401: 'Your session has ended. Please sign in again.',
  403: "You don't have access to this.",
  404: "That doesn't exist any more.",
  413: 'That file is too large.',
  429: 'Too many requests. Wait a moment, then try again.',
  502: 'The server is restarting. Please try again in a minute.',
  503: 'The server is busy right now. Please try again in a minute.',
  504: 'The server took too long to answer. Please try again.',
}

function errorFrom(status: number, body: unknown): ApiError {
  const b = (body ?? {}) as { error?: { code?: string; message?: string }; detail?: unknown }
  const detail = Array.isArray(b.detail) ? (b.detail[0] as { msg?: string })?.msg : typeof b.detail === 'string' ? b.detail : null
  const message = b.error?.message || detail || STATUS_MESSAGES[status]
    || (status >= 500 ? 'Something went wrong on our side. Please try again in a moment.' : 'That request didn\'t work. Please try again.')
  return new ApiError(status, b.error?.code || (status >= 500 ? 'server_error' : 'request_failed'), message)
}

async function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')

  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort('timeout'), TIMEOUT_MS)
  const outer = init.signal
  const forward = () => controller.abort(outer?.reason)
  outer?.addEventListener('abort', forward)
  try {
    return await fetch(`${BASE_URL}/api/v2${path}`, { ...init, headers, signal: controller.signal })
  } catch (err) {
    if (outer?.aborted) throw err   // the caller cancelled (e.g. React Query): not an error to show
    if (controller.signal.aborted) throw new ApiError(0, 'timeout', 'The server took too long to answer. Please try again.')
    throw new ApiError(0, 'network_error', typeof navigator !== 'undefined' && !navigator.onLine
      ? "You're offline. Check your internet connection and try again."
      : "Can't reach the server. Check your connection and try again in a moment.")
  } finally {
    clearTimeout(timer)
    outer?.removeEventListener('abort', forward)
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  if (method !== 'GET' && hasDemoSession()) throw new ApiError(403, 'demo_read_only', DEMO_READ_ONLY)
  let response = await send(path, init, await accessToken())

  if (response.status === 401 && hasDemoSession()) {
    const fresh = await accessToken(true)
    if (fresh) response = await send(path, init, fresh)
    if (response.status === 401) endDemo()
  } else if (response.status === 401 && !E2E_TOKEN && supabase) {
    // Usually an access token that expired while the tab slept. Refresh once and retry.
    const fresh = await accessToken(true)
    if (fresh) response = await send(path, init, fresh)
    if (response.status === 401) await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
  }

  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)   // a host's HTML error page isn't JSON
  if (!response.ok) throw errorFrom(response.status, body)
  return body as T
}

// ---------------------------------------------------------------------------------------------------------------
// Waking the backend. The free Render instance sleeps after 15 idle minutes and takes up to a minute to start.
// Ping it as soon as any page loads, so it is awake by the time the user has signed in, and let the UI say what's
// happening instead of looking broken.

export type BackendState = 'unknown' | 'waking' | 'up' | 'down'
let state: BackendState = 'unknown'
const listeners = new Set<(s: BackendState) => void>()

function setState(next: BackendState) {
  state = next
  listeners.forEach((fn) => fn(next))
}

export function backendState(): BackendState {
  return state
}

export function onBackendState(fn: (s: BackendState) => void): () => void {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

let waking: Promise<void> | null = null

/** Pings /health once (shared by every caller). Shows "waking" only if it takes more than a couple of seconds. */
export function wakeBackend(): Promise<void> {
  if (waking) return waking
  const slow = setTimeout(() => { if (state !== 'up') setState('waking') }, 2500)
  waking = (async () => {
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const controller = new AbortController()
        const timer = setTimeout(() => controller.abort(), TIMEOUT_MS)
        const res = await fetch(`${BASE_URL}/health`, { signal: controller.signal, cache: 'no-store' }).finally(() => clearTimeout(timer))
        if (res.ok) {
          setState('up')
          return
        }
      } catch {
        // no connection, or the host refused while starting: try again below
      }
      await new Promise((r) => setTimeout(r, 3000 * (attempt + 1)))
    }
    setState('down')
  })().finally(() => {
    clearTimeout(slow)
    waking = null
  })
  return waking
}
