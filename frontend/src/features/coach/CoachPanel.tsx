'use client'

/**
 * The coach, reachable from every page: a side panel that opens over whatever you're looking at and knows which
 * page that is. Any page can open it with a question already asked (`useCoach().ask(...)`), e.g. the dashboard's
 * insights or an interview report's "Ask the coach about this".
 *
 * One send mutation lives here and is shared by the panel and the full /dashboard/coach page, so "Thinking…" and
 * errors show wherever the conversation is open.
 */
import { usePathname } from 'next/navigation'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Maximize2, MessageSquare, X } from 'lucide-react'
import Link from 'next/link'

import { useSendMessage } from './hooks'
import { CoachChat } from './CoachChat'

type CoachState = {
  open: boolean
  setOpen: (open: boolean) => void
  /** Open the panel and send `question` right away, with the current page as context. */
  ask: (question: string) => void
  send: ReturnType<typeof useSendMessage>
  page: string
}

const CoachContext = createContext<CoachState | null>(null)

export function useCoach(): CoachState {
  const state = useContext(CoachContext)
  if (!state) throw new Error('useCoach must be used inside CoachProvider')
  return state
}

export function CoachProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname()
  const send = useSendMessage()
  const [open, setOpen] = useState(false)

  const ask = useCallback((question: string) => {
    setOpen(pathname !== '/dashboard/coach')
    if (question.trim() && !send.isPending) send.mutate({ content: question.trim(), page: pathname })
  }, [pathname, send])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const value = useMemo(() => ({ open, setOpen, ask, send, page: pathname }), [open, ask, send, pathname])
  return (
    <CoachContext.Provider value={value}>
      {children}
      {pathname !== '/dashboard/coach' && <CoachLauncher />}
      {open && <CoachDrawer />}
    </CoachContext.Provider>
  )
}

function CoachLauncher() {
  const { open, setOpen } = useCoach()
  if (open) return null
  return (
    <button type="button" onClick={() => setOpen(true)} data-testid="coach-launcher"
      className="fixed bottom-5 right-5 z-30 flex items-center gap-2 rounded-full border border-border bg-surface px-4 py-2.5 text-sm font-medium shadow-pop hover:border-border-strong">
      <MessageSquare className="h-4 w-4 text-primary" aria-hidden /> Ask coach
    </button>
  )
}

function CoachDrawer() {
  const { setOpen } = useCoach()
  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Coach">
      <div className="absolute inset-0 bg-black/30" onClick={() => setOpen(false)} />
      <aside className="absolute inset-y-0 right-0 flex w-full max-w-[440px] flex-col border-l border-border bg-bg shadow-pop">
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-surface px-4">
          <div>
            <p className="text-sm font-semibold">Coach</p>
            <p className="text-xs text-fg-muted">Sees your plan, scores and this page</p>
          </div>
          <div className="flex items-center gap-1">
            <Link href="/dashboard/coach" onClick={() => setOpen(false)} aria-label="Open full page"
              className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg" title="Open full page">
              <Maximize2 className="h-4 w-4" />
            </Link>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close coach"
              className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <CoachChat variant="panel" />
      </aside>
    </div>
  )
}
