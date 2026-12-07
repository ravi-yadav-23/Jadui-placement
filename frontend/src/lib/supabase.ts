import { createClient, type SupabaseClient } from '@supabase/supabase-js'

const url = (process.env.NEXT_PUBLIC_SUPABASE_URL || '').replace(/\/+$/, '')
const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || ''
// Set NEXT_PUBLIC_SUPABASE_PROXY=off to talk to supabase.co directly (e.g. `next start` behind another host).
const useProxy = process.env.NEXT_PUBLIC_SUPABASE_PROXY !== 'off'

/**
 * In the browser, Supabase is reached through our own domain (`/sb/*`, forwarded by next.config.js), never
 * *.supabase.co directly: some Indian ISPs block that domain, and sign-in then fails with a CORS error.
 */
function clientUrl(): string {
  if (useProxy && typeof window !== 'undefined') return `${window.location.origin}/sb`
  return url
}

/** Same key the direct URL would use, so changing the URL doesn't sign anyone out. */
function storageKey(): string | undefined {
  try {
    return `sb-${new URL(url).hostname.split('.')[0]}-auth-token`
  } catch {
    return undefined
  }
}

/** Supabase Auth client (the backend verifies its access tokens). Null when not configured. */
export const supabase: SupabaseClient | null = url && anonKey
  ? createClient(clientUrl(), anonKey, { auth: { storageKey: storageKey() } })
  : null

/** The Playwright E2E run has no Supabase; it builds the app with a test token instead. Never set in production. */
export const E2E_TOKEN = process.env.NEXT_PUBLIC_E2E_ACCESS_TOKEN || ''
