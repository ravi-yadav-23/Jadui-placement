'use client'

/**
 * Email links land here: /auth/confirm?token_hash=...&type=signup|recovery|email|invite|magiclink&next=/path
 *
 * Supabase's default email links point at *.supabase.co, which some Indian ISPs block. With the email templates set
 * to `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=...` (see docs/BACKLOG.md), the link opens our
 * own site and the token is verified through the /sb proxy instead.
 */
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { Suspense, useEffect, useRef, useState } from 'react'
import type { EmailOtpType } from '@supabase/supabase-js'

import { Notice, Spinner } from '@/components/ui'
import { AuthLayout, safeNext } from '@/features/auth/AuthForms'
import { authErrorMessage } from '@/features/auth/errors'
import { supabase } from '@/lib/supabase'

const TYPES: EmailOtpType[] = ['signup', 'recovery', 'invite', 'magiclink', 'email', 'email_change']

function Confirm() {
  const params = useSearchParams()
  const router = useRouter()
  const [error, setError] = useState('')
  const started = useRef(false)   // React strict mode runs effects twice; a token can only be used once

  useEffect(() => {
    if (started.current) return
    started.current = true
    const tokenHash = params.get('token_hash')
    const type = params.get('type') as EmailOtpType | null
    if (!supabase) return setError('Sign-in isn\'t configured on this site.')
    if (!tokenHash || !type || !TYPES.includes(type)) return setError('This link is incomplete. Open it again from your email.')
    supabase.auth.verifyOtp({ token_hash: tokenHash, type })
      .then(({ error }) => {
        if (error) setError(authErrorMessage(error))
        else router.replace(type === 'recovery' ? '/auth/reset' : safeNext(params.get('next')))
      })
      .catch((err) => setError(authErrorMessage(err)))
  }, [params, router])

  if (!error) return <Spinner label="Checking your link…" className="justify-center py-6" />
  return (
    <Notice>
      {error}{' '}
      <Link href="/auth/login" className="font-medium underline">Back to sign in</Link>
    </Notice>
  )
}

export default function ConfirmPage() {
  return (
    <AuthLayout title="One moment">
      <Suspense><Confirm /></Suspense>
    </AuthLayout>
  )
}
