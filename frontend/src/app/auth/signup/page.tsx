'use client'

import Link from 'next/link'
import { Suspense } from 'react'

import { TryDemoButton } from '@/features/demo/TryDemo'
import { AuthLayout, SignInOptions } from '@/features/auth/AuthForms'

export default function SignupPage() {
  return (
    <AuthLayout title="Create your account" subtitle="Free. Your data stays private to your account."
      footer={<>Already have an account? <Link href="/auth/login" className="font-medium text-primary hover:underline">Sign in</Link></>}>
      <Suspense><SignInOptions askName /></Suspense>
      <div className="mt-6 border-t border-border pt-5 text-center">
        <p className="mb-3 text-sm text-fg-muted">Just looking? See a student&apos;s plan, resume and mock interviews first.</p>
        <TryDemoButton variant="secondary" className="w-full" label="Try the demo, no sign-up" />
      </div>
    </AuthLayout>
  )
}
