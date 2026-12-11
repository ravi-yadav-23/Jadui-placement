'use client'

/** Past coach conversations: pick one to continue it, start a new one, or delete one. */
import { History, MessageSquare, SquarePen, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { Button, Skeleton } from '@/components/ui'
import { cn, timeAgo } from '@/lib/utils'
import { useCoach } from './CoachPanel'
import { useCoachThreads, useDeleteThread } from './hooks'

export function CoachHistory() {
  const { thread, setThread } = useCoach()
  const threads = useCoachThreads()
  const remove = useDeleteThread()
  const [showOnPhone, setShowOnPhone] = useState(false)
  const list = threads.data ?? []

  const pick = (id: string | null) => { setThread(id); setShowOnPhone(false) }

  return (
    <aside className="lg:sticky lg:top-4 lg:self-start" data-testid="coach-history">
      <div className="flex items-center gap-2">
        <Button className="flex-1" onClick={() => pick(null)} data-testid="coach-new-chat">
          <SquarePen className="h-4 w-4" /> New chat
        </Button>
        <Button variant="secondary" className="lg:hidden" onClick={() => setShowOnPhone((v) => !v)} aria-expanded={showOnPhone}>
          <History className="h-4 w-4" /> History{list.length ? ` (${list.length})` : ''}
        </Button>
      </div>
      <nav aria-label="Past conversations" className={cn('mt-3 lg:block', showOnPhone ? 'block' : 'hidden')}>
        <p className="mb-1.5 px-2 text-xs font-medium text-fg-subtle">Chat history</p>
        {threads.isLoading && <div className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /></div>}
        {!threads.isLoading && list.length === 0 && (
          <p className="px-2 text-sm text-fg-muted">Your conversations will be listed here.</p>
        )}
        <ul className="max-h-[60vh] space-y-0.5 overflow-y-auto lg:max-h-[calc(100vh-14rem)]">
          {list.map((t) => (
            <li key={t.id} className="group relative">
              <button type="button" onClick={() => pick(t.id)} aria-current={t.id === thread ? 'true' : undefined}
                className={cn('flex w-full items-start gap-2 rounded-md px-2 py-2 pr-8 text-left text-sm transition-colors',
                  t.id === thread ? 'bg-primary-soft text-primary-soft-fg' : 'hover:bg-subtle')}>
                <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden />
                <span className="min-w-0">
                  <span className="block truncate">{t.title || 'Conversation'}</span>
                  <span className="block text-xs text-fg-subtle">{timeAgo(t.updated_at)} · {Math.ceil(t.messages / 2)} question{t.messages > 2 ? 's' : ''}</span>
                </span>
              </button>
              <button type="button" aria-label={`Delete "${t.title}"`} title="Delete"
                onClick={() => confirm('Delete this conversation?') && remove.mutate(t.id, { onSuccess: () => { if (t.id === thread) setThread(null) } })}
                className="absolute right-1.5 top-2 rounded p-1 text-fg-subtle opacity-0 hover:bg-subtle hover:text-danger focus:opacity-100 group-hover:opacity-100">
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  )
}
