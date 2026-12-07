'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'

import { Button, Field, Input, Notice } from '@/components/ui'
import { Logo } from '@/components/shell/Logo'
import { supabase } from '@/lib/supabase'
import { useAuth } from './AuthProvider'
import { authErrorMessage, linkErrorFromUrl } from './errors'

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

export function LoginForm() {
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

export function SignupForm() {
  useRedirectIfSignedIn()
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!supabase || busy) return
    if (!form.name.trim()) return setError('Tell us your name.')
    if (form.password.length < 8) return setError('Use at least 8 characters for your password.')
    setBusy(true)
    setError('')
    try {
      const { data, error } = await supabase.auth.signUp({
        email: form.email.trim(), password: form.password,
        options: { data: { full_name: form.name.trim() }, emailRedirectTo: `${window.location.origin}/dashboard` },
      })
      if (error) setError(authErrorMessage(error))
      // With email confirmation on, Supabase answers an existing email with a user that has no identities (no error).
      else if (data.user && data.user.identities?.length === 0) setError('An account with this email already exists. Sign in instead.')
      else if (!data.session) setSent(true)   // email confirmation is on: the session starts after the link is clicked
    } catch (err) {
      setError(authErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return <Notice tone="primary">Check {form.email.trim()} for a confirmation link (look in spam too), then come back and sign in.</Notice>
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Name" htmlFor="name">
        <Input id="name" autoComplete="name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
      </Field>
      <Field label="Email" htmlFor="email">
        <Input id="email" type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      </Field>
      <Field label="Password" hint="At least 8 characters" htmlFor="password">
        <Input id="password" type="password" autoComplete="new-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      </Field>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" className="w-full" loading={busy} disabled={!supabase}>Create account</Button>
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
