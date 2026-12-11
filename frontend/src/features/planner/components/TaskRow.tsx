'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { BookOpen, CalendarClock, ChevronDown, ExternalLink, Mic, PlayCircle, SkipForward, Undo2 } from 'lucide-react'

import { Badge, Button, Dialog, Field, Input, Notice } from '@/components/ui'
import type { PlanTask } from '@/lib/api/types'
import { cn, formatMinutes, formatWeekday, isoDate } from '@/lib/utils'
import { useMoveTask, useUpdateTask } from '../hooks'
import { KINDS, subjectLabel } from '../labels'
import { useAuth } from '@/features/auth/AuthProvider'

type Resource = { title: string; url: string; kind?: 'video' | 'written' }
type Details = {
  problems?: string[]; resource?: Resource; resources?: Resource[]; how?: string; missed?: boolean; pinned?: boolean
  carried_from?: string; day_off?: boolean
  interview?: { track: string; topics?: string[] }
  covers?: { title: string; flag?: 'focus' | 'review' }[]
  added_because?: string
}

export function interviewHref(interview: { track: string; topics?: string[] }) {
  const params = new URLSearchParams({ track: interview.track })
  if (interview.topics?.length) params.set('topics', interview.topics.join(','))
  return `/dashboard/interview?${params}`
}

/** One task: checkbox, title, subject/kind/time, and details (problems, resource, mock interview link). */
export function TaskRow({ task, readOnly: locked = false }: { task: PlanTask; readOnly?: boolean }) {
  const { demo } = useAuth()
  const readOnly = locked || demo   // nothing can be ticked in the demo account
  const update = useUpdateTask()
  const [open, setOpen] = useState(false)
  const [moving, setMoving] = useState(false)
  // Optimistic status: the checkbox responds instantly; it rolls back if the request fails.
  const [status, setStatus] = useState(task.status)
  useEffect(() => { setStatus(task.status) }, [task.status])
  const setTo = (next: PlanTask['status']) => {
    setStatus(next)
    update.mutate({ id: task.id, status: next }, { onError: () => setStatus(task.status) })
  }
  const details = task.details as Details
  const done = status === 'done'
  const skipped = status === 'skipped'
  const hasDetails = Boolean(details.problems?.length || details.resource || details.how || details.interview
    || details.covers?.length)

  return (
    <li className="group" data-testid="task-row">
      <div className="flex items-start gap-3 py-2.5">
        <input type="checkbox" checked={done} disabled={readOnly || skipped}
          onChange={() => setTo(done ? 'todo' : 'done')}
          aria-label={done ? `Mark "${task.title}" as not done` : `Mark "${task.title}" as done`}
          className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded accent-[rgb(var(--primary))]" />
        <div className="min-w-0 flex-1">
          <button type="button" onClick={() => hasDetails && setOpen(!open)} disabled={!hasDetails}
            className={cn('flex w-full items-start gap-1 text-left text-sm', (done || skipped) && 'text-fg-subtle line-through')}>
            <span className="min-w-0 flex-1">{task.title}</span>
            {hasDetails && <ChevronDown className={cn('mt-0.5 h-4 w-4 shrink-0 text-fg-subtle transition-transform', open && 'rotate-180')} aria-hidden />}
          </button>
          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-subtle">
            <span>{subjectLabel(task.subject)}</span>
            <span aria-hidden>·</span>
            <span>{KINDS[task.kind]}</span>
            <span aria-hidden>·</span>
            <span className="tabular">{formatMinutes(task.minutes)}</span>
            {details.missed && <Badge tone="warning">{details.day_off ? 'Day off: moved' : 'Missed: moved to later days'}</Badge>}
            {details.carried_from && status === 'todo' && <Badge tone="primary" data-testid="carried">Moved from {formatWeekday(details.carried_from)}</Badge>}
            {skipped && !details.missed && <Badge>Skipped</Badge>}
            {details.pinned && <Badge>Moved</Badge>}
          </div>
          {!!details.covers?.length && !open && (
            <p className={cn('mt-1 line-clamp-1 text-xs text-fg-muted', (done || skipped) && 'text-fg-subtle')}>
              Covers: {details.covers.map((c) => c.title).join(' · ')}
            </p>
          )}
          {open && <TaskDetails details={details} />}
        </div>
        {!readOnly && status === 'todo' && (
          <div className="flex shrink-0 gap-0.5 opacity-100 sm:opacity-0 sm:transition-opacity sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
            <IconButton label="Move to another day" onClick={() => setMoving(true)}><CalendarClock className="h-4 w-4" /></IconButton>
            <IconButton label="Skip" onClick={() => setTo('skipped')}><SkipForward className="h-4 w-4" /></IconButton>
          </div>
        )}
        {!readOnly && skipped && !details.missed && (
          <IconButton label="Undo skip" onClick={() => setTo('todo')}><Undo2 className="h-4 w-4" /></IconButton>
        )}
      </div>
      {moving && <MoveDialog task={task} onClose={() => setMoving(false)} />}
    </li>
  )
}

function TaskDetails({ details }: { details: Details }) {
  const resources = details.resources?.length ? details.resources : details.resource ? [details.resource] : []
  return (
    <div className="mt-2 space-y-2 rounded-md bg-subtle px-3 py-2.5 text-sm">
      {!!details.covers?.length && (
        <div>
          <p className="text-xs font-medium text-fg-muted">In this session</p>
          <ul className="mt-1 space-y-1">
            {details.covers.map((c) => (
              <li key={c.title} className="flex items-start gap-2">
                <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-fg-subtle" aria-hidden />
                <span className="min-w-0">
                  {c.title}
                  {c.flag === 'focus' && <Badge tone="primary" className="ml-1.5">Focus</Badge>}
                  {c.flag === 'review' && <Badge className="ml-1.5">Quick review: on your resume</Badge>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {details.added_because && <p className="text-fg-muted"><span className="font-medium text-fg">Why this is here: </span>{details.added_because}</p>}
      {details.how && <p className="text-fg-muted">{details.how}</p>}
      {!!details.problems?.length && (
        <div>
          <p className="text-xs font-medium text-fg-muted">Suggested problems</p>
          <ul className="mt-1 space-y-0.5">
            {details.problems.map((p) => (
              <li key={p}>
                <a href={`https://leetcode.com/problemset/?search=${encodeURIComponent(p)}`} target="_blank" rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline">
                  {p} <ExternalLink className="h-3 w-3" aria-hidden />
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-wrap gap-3">
        {details.interview && (
          <Link href={interviewHref(details.interview)} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
            <Mic className="h-3.5 w-3.5" aria-hidden /> Start the mock interview
          </Link>
        )}
        {resources.map((r, i) => (
          <a key={r.url} href={r.url} target={r.url.startsWith('/') ? undefined : '_blank'} rel="noreferrer"
            className={cn('inline-flex items-center gap-1 hover:underline', i === 0 ? 'font-medium text-primary' : 'text-fg-muted hover:text-fg')}>
            {r.kind === 'video' ? <PlayCircle className="h-3.5 w-3.5" aria-hidden /> : <BookOpen className="h-3.5 w-3.5" aria-hidden />}
            {r.title} <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        ))}
      </div>
    </div>
  )
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} title={label} aria-label={label}
      className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg">
      {children}
    </button>
  )
}

function MoveDialog({ task, onClose }: { task: PlanTask; onClose: () => void }) {
  const move = useMoveTask()
  const [date, setDate] = useState(task.date)
  return (
    <Dialog open onClose={onClose} title="Move task" description={task.title}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={move.isPending} onClick={() => move.mutate({ id: task.id, date }, { onSuccess: onClose })}>Move</Button>
      </>}>
      <Field label="New day" htmlFor="move-date" hint="The task stays on that day when the plan re-plans.">
        <Input id="move-date" type="date" min={isoDate()} value={date} onChange={(e) => setDate(e.target.value)} />
      </Field>
      {move.error && <Notice className="mt-3">{move.error.message}</Notice>}
    </Dialog>
  )
}
