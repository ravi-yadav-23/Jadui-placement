'use client'

/** The coach conversation, used by the full page and the side panel. Suggestions are buttons; nothing runs until clicked. */
import { useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUp, Check, Loader2, Trash2 } from 'lucide-react'

import { Button, Notice, Spinner, Textarea } from '@/components/ui'
import { useCreateInterview } from '@/features/interview/hooks'
import { useMoveTask, useReplan, useUpdateTask } from '@/features/planner/hooks'
import type { CoachAction, CoachMessage, DashboardOverview } from '@/lib/api/types'
import { cn } from '@/lib/utils'
import { useClearCoach, useCoachMessages } from './hooks'
import { useCoach } from './CoachPanel'

const PAGES: Record<string, string> = {
  today: '/dashboard', planner: '/dashboard/planner', roadmap: '/dashboard/planner?tab=roadmap',
  progress: '/dashboard/planner?tab=progress', plan_setup: '/dashboard/planner/setup',
  interview: '/dashboard/interview', resume: '/dashboard/resume', settings: '/dashboard/settings',
}

/** Questions that fit the page you're on; on Today, the dashboard's own insights. */
function starters(page: string, dashboard: DashboardOverview | undefined): string[] {
  if (/^\/dashboard\/interview\/[^/]+$/.test(page)) {
    return ['Why did I lose marks in this interview?', 'Which topic from this interview should I study first?',
      'Is it in my plan already?']
  }
  if (page.startsWith('/dashboard/resume/analysis/')) {
    return ['What should I fix first here?', 'Which of these gaps matter most for this job?',
      'Should I add the missing skills to my study plan?']
  }
  if (page.startsWith('/dashboard/planner')) {
    return ['Is my plan realistic for my target date?', 'What should I focus on this week?', 'I missed yesterday. What now?']
  }
  const fromInsights = (dashboard?.insights ?? []).map((i) => i.ask)
  return [...fromInsights, 'What should I focus on this week?', 'How am I doing so far?',
    'Which topic should I practise in a mock interview?'].slice(0, 4)
}

export function CoachChat({ variant = 'page' }: { variant?: 'page' | 'panel' }) {
  const { send, page } = useCoach()
  const messages = useCoachMessages()
  const clear = useClearCoach()
  const dashboard = useQueryClient().getQueryData<DashboardOverview>(['dashboard'])
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const list = messages.data ?? []

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })   // returns a Promise in newer browsers: don't return it
  }, [list.length, send.isPending])

  const submit = (content: string) => {
    const value = content.trim()
    if (!value || send.isPending) return
    send.mutate({ content: value, page })
    setText('')
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit(text)
    }
  }
  const panel = variant === 'panel'

  return (
    <div className={cn('flex flex-col', panel ? 'min-h-0 flex-1' : 'min-h-[calc(100vh-12rem)]')}>
      <div className={cn('space-y-5', panel ? 'flex-1 overflow-y-auto px-4 py-4' : 'flex-1 pb-6')} aria-live="polite">
        {messages.isLoading && <Spinner label="Loading…" />}
        {!messages.isLoading && list.length === 0 && (
          <div className="rounded-lg border border-dashed border-border bg-surface p-5">
            <p className="font-medium">Ask about your plan, scores or this page</p>
            <p className="mt-1 text-sm text-fg-muted">The coach sees your plan, today&apos;s tasks, resume review, interview
              scores, gaps and the page you have open. Its suggestions are buttons; nothing happens until you click one.</p>
            <div className="mt-4 flex flex-wrap gap-2">
              {starters(page, dashboard).map((s) => (
                <button key={s} type="button" onClick={() => submit(s)} data-testid="coach-starter"
                  className="rounded-full border border-border bg-surface px-3 py-1.5 text-left text-sm hover:border-border-strong">{s}</button>
              ))}
            </div>
          </div>
        )}
        {list.map((m) => <Message key={m.id} message={m} />)}
        {send.isPending && (
          <p className="flex items-center gap-2 text-sm text-fg-muted"><Loader2 className="h-4 w-4 animate-spin" /> Looking at your data…</p>
        )}
        {send.error && <Notice>{send.error.message}</Notice>}
        <div ref={end} />
      </div>

      <form onSubmit={(e: FormEvent) => { e.preventDefault(); submit(text) }}
        className={cn('border-t border-border bg-bg pb-2 pt-3', panel ? 'px-4' : 'sticky bottom-0 -mx-1 px-1')}>
        <div className="relative">
          <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} maxLength={2000}
            placeholder="Ask the coach… (Enter to send)" className="resize-none pr-12" aria-label="Message" data-testid="coach-input" />
          <Button type="submit" size="sm" className="absolute bottom-2 right-2 h-8 w-8 p-0" disabled={!text.trim() || send.isPending} aria-label="Send">
            <ArrowUp className="h-4 w-4" />
          </Button>
        </div>
        {list.length > 0 && (
          <button type="button" onClick={() => confirm('Delete this conversation?') && clear.mutate()}
            className="mt-2 inline-flex items-center gap-1 text-xs text-fg-subtle hover:text-fg">
            <Trash2 className="h-3 w-3" /> Clear conversation
          </button>
        )}
      </form>
    </div>
  )
}

/** "**bold**" inside a line. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>
      : <Fragment key={i}>{part}</Fragment>)
}

/** The coach's small markdown: paragraphs, "- " bullet lists and **bold**. Rendered as React text, never HTML. */
export function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let bullets: string[] = []
  const flush = () => {
    if (bullets.length) {
      blocks.push(<ul key={blocks.length} className="list-disc space-y-1 pl-5">{bullets.map((b, i) => <li key={i}>{inline(b)}</li>)}</ul>)
      bullets = []
    }
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const bullet = line.match(/^[-*•]\s+(.*)$/)
    if (bullet) { bullets.push(bullet[1]); continue }
    flush()
    if (line) blocks.push(<p key={blocks.length}>{inline(line)}</p>)
  }
  flush()
  return <div className="space-y-2">{blocks}</div>
}

function Message({ message }: { message: CoachMessage }) {
  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-lg bg-subtle px-3.5 py-2.5 text-sm">{message.content}</p>
      </div>
    )
  }
  return (
    <div className="max-w-[92%]" data-testid="coach-reply">
      <p className="mb-1 text-xs font-medium text-fg-subtle">Coach</p>
      <div className="text-sm leading-relaxed"><RichText text={message.content} /></div>
      {!!message.actions?.length && (
        <div className="mt-3 flex flex-wrap gap-2">{message.actions.map((a, i) => <ActionButton key={i} action={a} />)}</div>
      )}
    </div>
  )
}

/** Runs a proposed action through the normal API, only when clicked. */
function ActionButton({ action }: { action: CoachAction }) {
  const router = useRouter()
  const { setOpen } = useCoach()
  const update = useUpdateTask()
  const move = useMoveTask()
  const replan = useReplan()
  const interview = useCreateInterview()
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const busy = update.isPending || move.isPending || replan.isPending || interview.isPending

  const run = () => {
    const ok = () => setDone(true)
    const fail = (e: Error) => setError(e.message)
    switch (action.type) {
      case 'open_page':
        setOpen(false)
        return router.push(PAGES[action.page ?? 'today'] ?? '/dashboard')
      case 'mark_task_done': return update.mutate({ id: action.task_id!, status: 'done' }, { onSuccess: ok, onError: fail })
      case 'move_task': return move.mutate({ id: action.task_id!, date: action.date! }, { onSuccess: ok, onError: fail })
      case 'replan': return replan.mutate(undefined, { onSuccess: ok, onError: fail })
      case 'start_interview':
        return interview.mutate({ track: action.track ?? 'fundamentals', mode: 'practice', question_count: 5, difficulty: 'any',
          topics: action.topics?.length ? action.topics : ['os', 'dbms', 'cn', 'oop'] },
        { onSuccess: (data) => { setOpen(false); router.push(`/dashboard/interview/${data.id}`) }, onError: fail })
    }
  }
  return (
    <span className="inline-flex flex-col">
      <Button variant="secondary" size="sm" onClick={run} loading={busy} disabled={done} data-testid="coach-action"
        className={cn(done && 'text-success')}>
        {done && <Check className="h-3.5 w-3.5" />} {action.label}
      </Button>
      {error && <span className="mt-1 text-xs text-danger">{error}</span>}
    </span>
  )
}
