'use client'

/**
 * "Continue with Google" without ever sending the browser to *.supabase.co.
 *
 * Supabase's usual Google flow (signInWithOAuth) redirects the browser to <project>.supabase.co/auth/v1/authorize
 * and Google sends it back to <project>.supabase.co/auth/v1/callback. Some Indian ISPs block that domain, so the
 * sign-in would die on a blocked page. Instead, Google's own button (Google Identity Services) gives us a signed
 * ID token in a popup, and we hand that token to Supabase with signInWithIdToken: a normal API call that goes
 * through our /sb proxy like every other auth call. Supabase checks the token's signature, audience (our client
 * ID) and nonce, then creates the user on first sign-in or signs the existing one in.
 *
 * Nonce: a random value we keep (raw) and give Google its SHA-256 hash. Google puts the hash in the token;
 * Supabase hashes the raw value we send and compares, so a token stolen from another page can't be replayed here.
 */
import { useEffect, useRef, useState } from 'react'

import { Notice, Spinner } from '@/components/ui'
import { supabase } from '@/lib/supabase'
import { authErrorMessage } from './errors'

// A Google OAuth client ID is public (it is in every page that shows the button), so the production one lives here;
// NEXT_PUBLIC_GOOGLE_CLIENT_ID overrides it, e.g. for a separate test client. The client SECRET is only in Supabase.
const PRODUCTION_CLIENT_ID = '656532872952-h79vhhgb3st971bbfcf7uv2hiiife0kd.apps.googleusercontent.com'
const CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || PRODUCTION_CLIENT_ID
const SCRIPT_URL = 'https://accounts.google.com/gsi/client'

/** The Google button is shown only when a client ID is configured (and Supabase is). */
export const googleConfigured = Boolean(CLIENT_ID && supabase)

type GoogleCredential = { credential: string }
type GoogleIdentity = {
  initialize(config: { client_id: string; nonce: string; callback: (response: GoogleCredential) => void;
    ux_mode?: 'popup'; itp_support?: boolean }): void
  renderButton(parent: HTMLElement, options: Record<string, string | number>): void
}
declare global {
  interface Window { google?: { accounts: { id: GoogleIdentity } } }
}

let scriptLoading: Promise<void> | null = null

function loadGoogleScript(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve()
  scriptLoading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT_URL
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => {
      scriptLoading = null   // let the next visit try again
      script.remove()
      reject(new Error('Google sign-in script failed to load'))
    }
    document.head.appendChild(script)
  })
  return scriptLoading
}

function randomNonce(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32))
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

export function GoogleButton() {
  const container = useRef<HTMLDivElement>(null)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!googleConfigured) return
    let cancelled = false
    ;(async () => {
      try {
        await loadGoogleScript()
        const nonce = randomNonce()
        const hashed = await sha256Hex(nonce)
        const google = window.google?.accounts?.id
        if (cancelled || !container.current || !google) return
        google.initialize({
          client_id: CLIENT_ID,
          nonce: hashed,
          ux_mode: 'popup',
          itp_support: true,
          callback: async ({ credential }) => {
            if (!supabase) return
            setBusy(true)
            setError('')
            try {
              const { error } = await supabase.auth.signInWithIdToken({ provider: 'google', token: credential, nonce })
              if (error) setError(authErrorMessage(error))
              // Success: AuthProvider sees the new session and the page redirects to where the user was going.
            } catch (err) {
              setError(authErrorMessage(err))
            } finally {
              setBusy(false)
            }
          },
        })
        google.renderButton(container.current, {
          type: 'standard', theme: 'outline', size: 'large', text: 'continue_with', shape: 'rectangular',
          logo_alignment: 'center', width: Math.min(400, Math.max(200, container.current.clientWidth)),
        })
        setReady(true)
      } catch {
        if (!cancelled) setError("Couldn't load Google sign-in. Check your connection, or use an email code below.")
      }
    })()
    return () => { cancelled = true }
  }, [])

  if (!googleConfigured) return null
  return (
    <div className="space-y-3">
      {/* Google's script owns this div's content, so React never renders children into it. */}
      <div ref={container} className={ready ? 'flex min-h-[44px] w-full justify-center' : 'w-full'} />
      {!ready && !error && <Spinner label="Loading Google sign-in…" className="justify-center py-2" />}
      {busy && <Spinner label="Signing you in…" className="justify-center" />}
      {error && <Notice>{error}</Notice>}
    </div>
  )
}
