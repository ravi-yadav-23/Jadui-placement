/**
 * The last copy of a few big pages (the plan, Today) kept in localStorage, per user, so a page opens instantly
 * with what you saw last time while the fresh copy loads. The fresh copy always replaces it; while the old one is on
 * screen, task checkboxes are disabled (a re-plan may have replaced those tasks).
 */
const PREFIX = 'jp:snapshot:'
const MAX_AGE_MS = 7 * 24 * 3600 * 1000

type Stored<T> = { user: string; savedAt: number; data: T }

export function readSnapshot<T>(user: string | undefined, key: string): T | undefined {
  if (!user || typeof window === 'undefined') return undefined
  try {
    const raw = window.localStorage.getItem(PREFIX + key)
    if (!raw) return undefined
    const stored = JSON.parse(raw) as Stored<T>
    if (stored.user !== user || Date.now() - stored.savedAt > MAX_AGE_MS) return undefined
    return stored.data
  } catch {
    return undefined
  }
}

export function writeSnapshot<T>(user: string | undefined, key: string, data: T): void {
  if (!user || typeof window === 'undefined') return
  try {
    const stored: Stored<T> = { user, savedAt: Date.now(), data }
    window.localStorage.setItem(PREFIX + key, JSON.stringify(stored))
  } catch {
    // storage full or blocked (private mode): the page just loads normally
  }
}

export function removeSnapshot(key: string): void {
  try { window.localStorage.removeItem(PREFIX + key) } catch { /* ignore */ }
}

/** On sign-out and "delete my data". */
export function clearSnapshots(): void {
  if (typeof window === 'undefined') return
  try {
    Object.keys(window.localStorage).filter((k) => k.startsWith(PREFIX)).forEach((k) => window.localStorage.removeItem(k))
  } catch {
    // ignore
  }
}
