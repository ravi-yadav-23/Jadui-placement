/**
 * The read-only demo account ("Try the demo"). The backend hands out a short demo session (no Supabase sign-in);
 * it is kept in localStorage and used instead of a Supabase token while it lasts.
 *
 * The backend refuses every change and every AI call for the demo account. The frontend also hides or disables
 * those buttons and says why, so visitors aren't met with errors.
 */
export type DemoSession = { access_token: string; expires_at: number; user_id: string; name: string; started: number }

const KEY = 'jadui-demo-session'
const RENEW_AFTER_MS = 60 * 60 * 1000   // ask again after an hour: the backend rebuilds the demo once a day
const listeners = new Set<() => void>()

function baseUrl(): string {
  return (process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000').replace(/\/$/, '')
}

export function getDemoSession(): DemoSession | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.localStorage.getItem(KEY)
    if (!raw) return null
    const session = JSON.parse(raw) as DemoSession
    if (!session.access_token || session.expires_at * 1000 < Date.now() + 60_000) return null
    return session
  } catch {
    return null
  }
}

export function isDemo(): boolean {
  return getDemoSession() !== null
}

export function onDemoChange(fn: () => void): () => void {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

function notify() {
  listeners.forEach((fn) => fn())
}

/** Opens a demo session. The first visit of a day can take a few seconds (the backend prepares the demo). */
export async function startDemo(): Promise<DemoSession> {
  const res = await fetch(`${baseUrl()}/api/v2/demo/session`, { method: 'POST' })
  const body = await res.json().catch(() => null)
  if (!res.ok || !body?.access_token) {
    throw new Error(body?.error?.message || "The demo couldn't be opened. Please try again in a minute.")
  }
  const session: DemoSession = { ...body, started: Date.now() }
  window.localStorage.setItem(KEY, JSON.stringify(session))
  notify()
  return session
}

/** A fresh session when the current one is old or expired; null if the visitor isn't in the demo. */
export async function demoToken(forceRenew = false): Promise<string | null> {
  const raw = typeof window === 'undefined' ? null : window.localStorage.getItem(KEY)
  if (!raw) return null
  const current = getDemoSession()
  if (current && !forceRenew && Date.now() - current.started < RENEW_AFTER_MS) return current.access_token
  try {
    return (await startDemo()).access_token
  } catch {
    return current?.access_token ?? null
  }
}

export function hasDemoSession(): boolean {
  return typeof window !== 'undefined' && window.localStorage.getItem(KEY) !== null
}

export function endDemo() {
  if (typeof window === 'undefined') return
  window.localStorage.removeItem(KEY)
  notify()
}

export const DEMO_READ_ONLY = "This is the demo account, so nothing can be changed here. Sign up free to use it for real."
export const DEMO_AI_OFF = 'The AI coach is switched off in the demo. Sign up free to chat with a coach that knows your own plan.'
