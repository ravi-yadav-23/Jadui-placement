'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'

import { Button, Field, Input, Notice } from '@/components/ui'
import { Logo } from '@/components/shell/Logo'
import { supabase } from '@/lib/supabase'
import { useAuth } from './AuthProvider'
import { authErrorMessage, linkErrorFromUrl } from './errors'
import { GoogleButton, googleConfigured } from './GoogleButton'

export function AuthLayout({ title, subtitle, children, footer }: {
  title: string; subtitle?: string; children: ReactNode; footer?: ReactNode
}) {
  const { configured } = useAuth()
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-12">
      <Logo className="mb-8" />
      <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6 shadow-sm">
        <h1 className="text-xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-fg-muted">{subtitle}</p>}
        {!configured && (
          <Notice tone="warning" className="mt-4">
            Sign-in isn&apos;t configured: set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY.
          </Notice>
        )}
        <div className="mt-5">{children}</div>
      </div>
      {footer && <p className="mt-6 text-sm text-fg-muted">{footer}</p>}
    </div>
  )
}

/** Only same-site paths: "//evil.com" or "/\evil.com" would leave the site. */
export function safeNext(next: string | null | undefined, fallback = '/dashboard'): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) return fallback
  return next
}

function useRedirectIfSignedIn() {
  const { user } = useAuth()
  const router = useRouter()
  const next = useSearchParams().get('next') || '/dashboard'
  useEffect(() => { if (user) router.replace(safeNext(next)) }, [user, router, next])
}

/**
 * Google, or a one-time code by email. Both create the account on first use, so sign-in and sign-up are the same
 * flow; the sign-up page only adds a name field (Google accounts bring their own name).
 */
export function SignInOptions({ askName = false }: { askName?: boolean }) {
  useRedirectIfSignedIn()
  const [linkError, setLinkError] = useState<string | null>(null)
  useEffect(() => { setLinkError(linkErrorFromUrl()) }, [])
  return (
    <div className="space-y-5">
      {linkError && <Notice>{linkError}</Notice>}
      {googleConfigured && (
        <>
          <GoogleButton />
          <div className="flex items-center gap-3 text-xs text-fg-muted" aria-hidden>
            <span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" />
          </div>
        </>
      )}
      <EmailCodeForm askName={askName} />
    </div>
  )
}

const RESEND_SECONDS = 60   // Supabase refuses a second code to the same address within 60 s by default

/** Step 1: email (and name on sign-up) -> Supabase emails a code. Step 2: type the code -> signed in. */
export function EmailCodeForm({ askName = false }: { askName?: boolean }) {
  const [step, setStep] = useState<'email' | 'code'>('email')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [wait, setWait] = useState(0)

  useEffect(() => {
    if (wait <= 0) return
    const timer = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(timer)
  }, [wait])

  const sendCode = async () => {
    if (!supabase || busy) return
    if (askName && !name.trim()) return setError('Tell us your name.')
    setBusy(true)
    setError('')
    try {
      const { error } = await supabase.auth.signInWithOtp({
        email: email.trim(),
        options: {
          shouldCreateUser: true,   // first code for a new address creates the account
          data: askName ? { full_name: name.trim() } : undefined,   // only stored when the account is created
          emailRedirectTo: `${window.location.origin}/dashboard`,
        },
      })
      if (error) return setError(authErrorMessage(error))
      setStep('code')
      setCode('')
      setWait(RESEND_SECONDS)
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const verify = async (e: FormEvent) => {
    e.preventDefault()
    if (!supabase || busy) return
    const token = code.replace(/\s/g, '')
    if (!/^\d{6,10}$/.test(token)) return setError('Enter the code from the email (numbers only).')
    setBusy(true)
    setError('')
    try {
      const { error } = await supabase.auth.verifyOtp({ email: email.trim(), token, type: 'email' })
      if (error) setError(authErrorMessage(error))
      // Success: AuthProvider sees the session and useRedirectIfSignedIn moves on.
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (step === 'code') {
    return (
      <form onSubmit={verify} className="space-y-4">
        <Notice tone="primary">
          We sent a sign-in code to <strong>{email.trim()}</strong>. It can take a minute; check spam too.
        </Notice>
        <Field label="Code" htmlFor="code">
          <Input id="code" inputMode="numeric" autoComplete="one-time-code" maxLength={10} required autoFocus
            value={code} onChange={(e) => setCode(e.target.value.replace(/[^\d\s]/g, ''))} />
        </Field>
        {error && <Notice>{error}</Notice>}
        <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Verify and continue</Button>
        <div className="flex justify-between text-sm">
          <button type="button" className="text-primary hover:underline" onClick={() => { setStep('email'); setError('') }}>
            Use a different email
          </button>
          <button type="button" className="text-primary hover:underline disabled:text-fg-muted disabled:no-underline"
            disabled={wait > 0 || busy} onClick={sendCode}>
            {wait > 0 ? `Resend in ${wait}s` : 'Resend code'}
          </button>
        </div>
      </form>
    )
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); void sendCode() }} className="space-y-4">
      {askName && (
        <Field label="Name" htmlFor="name">
          <Input id="name" autoComplete="name" required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
      )}
      <Field label="Email" htmlFor="email">
        <Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Email me a code</Button>
    </form>
  )
}

/** Accounts made with a password (e.g. the demo account) can still sign in with it. */
export function PasswordLoginForm() {
  useRedirectIfSignedIn()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { const linkError = linkErrorFromUrl(); if (linkError) setError(linkError) }, [])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!supabase || busy) return
    setBusy(true)
    setError('')
    try {
      const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password })
      if (error) setError(authErrorMessage(error))
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Email" htmlFor="email">
        <Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      <Field label={<span className="flex justify-between">Password <Link href="/auth/forgot" className="font-normal text-primary hover:underline">Forgot?</Link></span>} htmlFor="password">
        <Input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Sign in</Button>
    </form>
  )
}

export function ForgotForm() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!supabase || busy) return
    setBusy(true)
    setError('')
    try {
      const { error } = await supabase.auth.resetPasswordForEmail(email.trim(), { redirectTo: `${window.location.origin}/auth/reset` })
      if (error) setError(authErrorMessage(error))
      else setSent(true)
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  if (sent) return <Notice tone="primary">If an account exists for {email.trim()}, a reset link is on its way (check spam too).</Notice>
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Email" htmlFor="email">
        <Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Send reset link</Button>
    </form>
  )
}

/** Opened from the reset email: Supabase reads the recovery token from the URL (or /auth/confirm did) and starts a session. */
export function ResetForm() {
  const router = useRouter()
  const { user, loading } = useAuth()
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [linkError, setLinkError] = useState<string | null>(null)
  useEffect(() => { setLinkError(linkErrorFromUrl()) }, [])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!supabase || busy) return
    if (password.length < 8) return setError('Use at least 8 characters.')
    setBusy(true)
    setError('')
    try {
      const { error } = await supabase.auth.updateUser({ password })
      if (error) setError(authErrorMessage(error))
      else router.replace('/dashboard')
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) return null
  if (!user) {
    return (
      <Notice tone="warning">
        {linkError || 'Open this page from the reset link in your email.'}{' '}
        <Link href="/auth/forgot" className="font-medium underline">Send a new link</Link>
      </Notice>
    )
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="New password" hint="At least 8 characters" htmlFor="password">
        <Input id="password" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Save password</Button>
    </form>
  )
}
