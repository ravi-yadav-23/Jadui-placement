'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState, type ComponentProps } from 'react'
import { Eye, LogOut, Sparkles } from 'lucide-react'

import { Button } from '@/components/ui'
import { useAuth } from '@/features/auth/AuthProvider'
import { endDemo, startDemo } from '@/lib/demo'

/** "Try the demo": opens the read-only demo account. The first open of a day can take a few seconds. */
export function TryDemoButton({ label = 'Try the demo', ...props }: { label?: string } & Omit<ComponentProps<typeof Button>, 'onClick'>) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [slow, setSlow] = useState(false)

  const open = async () => {
    setBusy(true)
    setError('')
    const timer = setTimeout(() => setSlow(true), 4000)
    try {
      await startDemo()
      router.push('/dashboard')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The demo could not be opened. Please try again.')
      setBusy(false)
    } finally {
      clearTimeout(timer)
    }
  }

  return (
    <span className={props.className?.includes('w-full') ? 'flex w-full flex-col items-center' : 'inline-flex flex-col items-center'}>
      <Button {...props} loading={busy} onClick={open} data-testid="try-demo">
        {!busy && <Eye className="h-4 w-4" aria-hidden />} {busy ? 'Opening the demo…' : label}
      </Button>
      {busy && slow && <span className="mt-2 text-xs text-fg-subtle">Waking the server. This can take up to a minute.</span>}
      {error && <span role="alert" className="mt-2 text-xs text-danger">{error}</span>}
    </span>
  )
}

/** A strip at the top of every page in the demo: what this is, and the way out. */
export function DemoBanner() {
  const { demo, user } = useAuth()
  const router = useRouter()
  if (!demo) return null
  return (
    <div data-testid="demo-banner"
      className="sticky top-12 z-10 -mx-4 -mt-6 mb-6 border-b border-primary/25 bg-primary-soft px-4 py-2 text-sm sm:-mx-8 sm:-mt-8 sm:px-8 md:top-0">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-4 gap-y-1.5">
        <p className="flex w-full min-w-0 items-center gap-2 sm:w-auto sm:flex-1">
          <Sparkles className="h-4 w-4 shrink-0 text-primary" aria-hidden />
          <span>
            <span className="font-medium">Demo account.</span>{' '}
            <span className="text-fg-muted">You&apos;re looking at {user?.name ?? 'a student'}&apos;s prep, 8 weeks into a 16-week plan. Nothing here can be changed.</span>
          </span>
        </p>
        <div className="flex items-center gap-2">
          <Link href="/auth/signup" onClick={() => endDemo()}
            className="rounded-md bg-primary px-3 py-1 text-sm font-medium text-primary-fg hover:bg-primary-hover">
            Create your free account
          </Link>
          <button type="button" onClick={() => { endDemo(); router.replace('/') }} data-testid="exit-demo"
            className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-sm text-fg-muted hover:bg-subtle hover:text-fg">
            <LogOut className="h-3.5 w-3.5" aria-hidden /> Exit demo
          </button>
        </div>
      </div>
    </div>
  )
}

/** Shown in place of a control that would change something. */
export function DemoNote({ children, className }: { children?: React.ReactNode; className?: string }) {
  return (
    <p className={className ?? 'text-sm text-fg-muted'} data-testid="demo-note">
      {children ?? 'Not available in the demo.'}{' '}
      <Link href="/auth/signup" onClick={() => endDemo()} className="font-medium text-primary hover:underline">Sign up free</Link> to use it.
    </p>
  )
}
