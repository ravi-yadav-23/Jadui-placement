'use client'

import { useEffect, useState } from 'react'
import { Loader2, WifiOff } from 'lucide-react'

import { backendState, onBackendState, wakeBackend, type BackendState } from '@/lib/api/client'

/**
 * A small bottom banner while the backend is starting (free hosting sleeps when idle) or can't be reached.
 * Hidden the rest of the time. Mounted once, for every page, in app/providers.tsx.
 */
export function BackendStatus() {
  const [state, setState] = useState<BackendState>(backendState())

  useEffect(() => {
    const off = onBackendState(setState)
    void wakeBackend()
    // Coming back online after a drop: check again.
    const retry = () => { void wakeBackend() }
    window.addEventListener('online', retry)
    return () => { off(); window.removeEventListener('online', retry) }
  }, [])

  if (state !== 'waking' && state !== 'down') return null
  return (
    <div role="status" aria-live="polite"
      className="fixed inset-x-0 bottom-4 z-50 mx-auto flex w-fit max-w-[calc(100%-2rem)] items-center gap-2.5 rounded-lg border border-border bg-surface px-4 py-2.5 text-sm shadow-lg">
      {state === 'waking' ? (
        <>
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-primary" aria-hidden />
          <span>Starting the server. The first load after a quiet spell can take up to a minute.</span>
        </>
      ) : (
        <>
          <WifiOff className="h-4 w-4 shrink-0 text-danger" aria-hidden />
          <span>Can&apos;t reach the server.</span>
          <button onClick={() => { void wakeBackend() }} className="font-medium text-primary hover:underline">Try again</button>
        </>
      )}
    </div>
  )
}
