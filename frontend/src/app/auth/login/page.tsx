'use client'

import Link from 'next/link'
import { Suspense, useState } from 'react'

import { TryDemoButton } from '@/features/demo/TryDemo'
import { AuthLayout, PasswordLoginForm, SignInOptions } from '@/features/auth/AuthForms'

export default function LoginPage() {
  const [withPassword, setWithPassword] = useState(false)
  return (
    <AuthLayout title="Sign in" subtitle="Welcome back. Pick up where you left off."
      footer={<>New here? <Link href="/auth/signup" className="font-medium text-primary hover:underline">Create an account</Link></>}>
      <Suspense>{withPassword ? <PasswordLoginForm /> : <SignInOptions />}</Suspense>
      <button type="button" className="mt-4 w-full text-center text-sm text-fg-muted hover:text-fg hover:underline"
        onClick={() => setWithPassword(!withPassword)}>
        {withPassword ? 'Use Google or an email code instead' : 'Sign in with a password instead'}
      </button>
      <div className="mt-6 border-t border-border pt-5 text-center">
        <p className="mb-3 text-sm text-fg-muted">Just looking? See a student&apos;s plan, resume and mock interviews first.</p>
        <TryDemoButton variant="secondary" className="w-full" label="Try the demo, no sign-up" />
      </div>
    </AuthLayout>
  )
}
