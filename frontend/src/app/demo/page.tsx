'use client'

import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'

import { Button, Spinner } from '@/components/ui'
import { Logo } from '@/components/shell/Logo'
import { startDemo } from '@/lib/demo'

/** A shareable link straight into the read-only demo account: /demo */
export default function DemoPage() {
  const router = useRouter()
  const [error, setError] = useState('')
  const started = useRef(false)

  const open = useCallback(() => {
    setError('')
    startDemo()
      .then(() => router.replace('/dashboard'))
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'The demo could not be opened.'))
  }, [router])

  useEffect(() => {
    if (started.current) return
    started.current = true
    open()
  }, [open])

  return (
    <div className="grid min-h-screen place-items-center px-5">
      <div className="max-w-sm text-center">
        <Logo className="justify-center" />
        {error ? (
          <div className="mt-8 space-y-4">
            <p role="alert" className="text-sm text-danger">{error}</p>
            <Button onClick={open}>Try again</Button>
          </div>
        ) : (
          <div className="mt-8 space-y-2">
            <Spinner label="Opening the demo…" className="justify-center" />
            <p className="text-sm text-fg-subtle">The first visit can take up to a minute while the server wakes up.</p>
          </div>
        )}
      </div>
    </div>
  )
}
