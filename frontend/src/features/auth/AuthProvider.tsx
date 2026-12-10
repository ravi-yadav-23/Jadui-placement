'use client'

/**
 * Who is signed in. Wraps Supabase Auth's session and keeps it up to date (sign in/out in another tab, token
 * refresh). In the E2E run there is no Supabase: a fixed test user stands in, matching the backend test token.
 */
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import type { User } from '@supabase/supabase-js'

import { clearSnapshots } from '@/lib/snapshot'
import { E2E_TOKEN, supabase } from '@/lib/supabase'

type AuthUser = { id: string; email: string; name: string; provider: string }
type AuthState = {
  user: AuthUser | null; loading: boolean; configured: boolean; signOut: (everywhere?: boolean) => Promise<void>
  updateName: (name: string) => Promise<void>
}

const AuthContext = createContext<AuthState>({ user: null, loading: true, configured: false, signOut: async () => {}, updateName: async () => {} })

function toUser(user: User): AuthUser {
  const email = user.email ?? ''
  const name = (user.user_metadata?.full_name as string | undefined) || email.split('@')[0]
  return { id: user.id, email, name, provider: (user.app_metadata?.provider as string | undefined) ?? 'email' }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const queryClient = useQueryClient()
  const lastUserId = useRef<string | null | undefined>(undefined)

  // A different account (or none): forget everything fetched for the previous one, in memory and on disk.
  useEffect(() => {
    if (loading) return
    const id = user?.id ?? null
    if (lastUserId.current !== undefined && lastUserId.current !== id) queryClient.clear()
    if (id === null) clearSnapshots()
    lastUserId.current = id
  }, [user?.id, loading, queryClient])

  useEffect(() => {
    if (E2E_TOKEN) {
      setUser({ id: 'e2e-user', email: 'e2e@test.dev', name: 'Test Student', provider: 'email' })
      setLoading(false)
      return
    }
    if (!supabase) {
      setLoading(false)
      return
    }
    // If this fails (offline, sign-in service unreachable) show the signed-out state instead of spinning forever.
    supabase.auth.getSession()
      .then(({ data }) => setUser(data.session ? toUser(data.session.user) : null))
      .catch(() => setUser(null))
      .finally(() => setLoading(false))
    const { data } = supabase.auth.onAuthStateChange((_event, session) => setUser(session ? toUser(session.user) : null))
    return () => data.subscription.unsubscribe()
  }, [])

  /** `everywhere`: also end the sessions on your other devices. */
  const signOut = async (everywhere = false) => {
    if (supabase) {
      // Offline, the server-side sign-out fails; still forget the session on this device.
      const { error } = await supabase.auth.signOut({ scope: everywhere ? 'global' : 'local' }).catch((err) => ({ error: err }))
      if (error) await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
    }
    setUser(null)
  }

  const updateName = async (name: string) => {
    if (supabase && !E2E_TOKEN) {
      const { data, error } = await supabase.auth.updateUser({ data: { full_name: name } })
      if (error) throw error
      if (data.user) setUser(toUser(data.user))
    } else {
      setUser((u) => (u ? { ...u, name } : u))
    }
  }

  return (
    <AuthContext.Provider value={{ user, loading, configured: Boolean(supabase || E2E_TOKEN), signOut, updateName }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
