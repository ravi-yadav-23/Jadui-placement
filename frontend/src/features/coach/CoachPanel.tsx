'use client'

/**
 * The coach, reachable from every page: a side panel that opens over whatever you're looking at and knows which
 * page that is. Any page can open it with a question already asked (`useCoach().ask(...)`), e.g. the dashboard's
 * insights or an interview report's "Ask the coach about this".
 *
 * One send mutation lives here and is shared by the panel and the full /dashboard/coach page, so "Thinking…" and
 * errors show wherever the conversation is open. So does the open conversation (`thread`) and the speaker that reads
 * replies aloud. A question asked from a page (`ask`) starts a new conversation.
 */
import { usePathname } from 'next/navigation'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Maximize2, MessageSquare, SquarePen, X } from 'lucide-react'
import Link from 'next/link'

import { useSpeaker } from '@/lib/speaker'
import { useCoachThreads, useSendMessage } from './hooks'
import { CoachChat } from './CoachChat'
import { useAuth } from '@/features/auth/AuthProvider'

type CoachState = {
  open: boolean
  setOpen: (open: boolean) => void
  /** Open the panel and send `question` right away (in a new conversation), with the current page as context. */
  ask: (question: string) => void
  send: ReturnType<typeof useSendMessage>
  /** Send in the open conversation. */
  sendMessage: (content: string, options?: { onError?: () => void }) => void
  page: string
  /** The open conversation: an id, `null` for a new chat, `undefined` while the list is loading. */
  thread: string | null | undefined
  setThread: (thread: string | null) => void
  speaker: ReturnType<typeof useSpeaker>
}

const CoachContext = createContext<CoachState | null>(null)

export function useCoach(): CoachState {
  const state = useContext(CoachContext)
  if (!state) throw new Error('useCoach must be used inside CoachProvider')
  return state
}

export function CoachProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname()
  const { demo } = useAuth()
  const send = useSendMessage()
  const speaker = useSpeaker('voice:coach', false)
  const [open, setOpen] = useState(false)
  const onCoachPage = pathname === '/dashboard/coach'
  const threads = useCoachThreads(!demo && (open || onCoachPage))
  // Until you pick one, the most recent conversation is open (or a new chat if there is none).
  const [chosen, setChosen] = useState<string | null | undefined>(undefined)
  const thread = chosen !== undefined ? chosen : threads.data ? (threads.data[0]?.id ?? null) : undefined

  const { enabled: speakReplies, speak } = speaker
  const deliver = useCallback((content: string, threadId: string | null | undefined, onError?: () => void) => {
    send.mutate({ content, page: pathname, thread_id: threadId ?? null }, {
      onSuccess: (reply) => {
        setChosen(reply.thread_id)
        if (speakReplies) speak(reply.content, reply.id)
      },
      onError,
    })
  }, [send, pathname, speakReplies, speak])

  const sendMessage = useCallback((content: string, options?: { onError?: () => void }) => {
    if (content.trim() && !send.isPending) deliver(content.trim(), thread, options?.onError)
  }, [deliver, send.isPending, thread])

  const ask = useCallback((question: string) => {
    setOpen(!onCoachPage)
    if (demo || !question.trim() || send.isPending) return   // the demo's coach is switched off (no AI)
    setChosen(null)                       // a question from a page starts its own conversation
    deliver(question.trim(), null)
  }, [onCoachPage, send.isPending, deliver, demo])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const value = useMemo(() => ({ open, setOpen, ask, send, sendMessage, page: pathname, thread, setThread: setChosen, speaker }),
    [open, ask, send, sendMessage, pathname, thread, speaker])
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
  const { setOpen, setThread, thread } = useCoach()
  const { demo } = useAuth()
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
            {thread !== null && !demo && (
              <button type="button" onClick={() => setThread(null)} aria-label="New chat" title="New chat" data-testid="coach-new-chat"
                className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg">
                <SquarePen className="h-4 w-4" />
              </button>
            )}
            <Link href="/dashboard/coach" onClick={() => setOpen(false)} aria-label="Open full page and chat history"
              className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg" title="Full page and chat history">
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
