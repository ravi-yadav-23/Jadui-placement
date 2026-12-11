'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { BookOpen, CalendarClock, Check, ChevronDown, Code2, ExternalLink, Mic, PlayCircle, SkipForward, Timer, Undo2, X, XCircle } from 'lucide-react'

import { Badge, Button, DatePicker, Dialog, Field, Input, Notice } from '@/components/ui'
import type { PlanTask } from '@/lib/api/types'
import { cn, formatMinutes, formatWeekday, isoDate } from '@/lib/utils'
import { useDropTask, useMoveTask, useTaskFeedback, useUpdateTask } from '../hooks'
import { KINDS, subjectLabel } from '../labels'
import { startFocus, useFocusTimer } from '../focusTimer'
import { useAuth } from '@/features/auth/AuthProvider'

type Resource = { title: string; url: string; kind?: 'video' | 'written' | 'practice' }
type Details = {
  problems?: string[]; resource?: Resource; resources?: Resource[]; how?: string; missed?: boolean; pinned?: boolean
  carried_from?: string; day_off?: boolean; late?: boolean; dropped?: boolean; set_aside?: boolean
  actual_minutes?: number; felt?: 'easy' | 'ok' | 'hard'; work?: number; memory?: number; grade?: string
  drive?: { company: string; date: string }
  interview?: { track: string; topics?: string[] }
  covers?: { title: string; flag?: 'focus' | 'review' }[]
  added_because?: string
  focus_because?: string
}

export function interviewHref(interview: { track: string; topics?: string[] }) {
  const params = new URLSearchParams({ track: interview.track })
  if (interview.topics?.length) params.set('topics', interview.topics.join(','))
  return `/dashboard/interview?${params}`
}

/**
 * One task: checkbox, title, subject/kind/time, and details (problems, resource, mock interview link).
 * `late`: a task from the last few days. It can still be ticked ("I did it yesterday"), and the plan then takes the
 * work it had moved to later days back out.
 */
export function TaskRow({ task, readOnly: locked = false, late = false }: { task: PlanTask; readOnly?: boolean; late?: boolean }) {
  const { demo } = useAuth()
  const readOnly = locked || demo   // nothing can be ticked in the demo account
  const update = useUpdateTask()
  const [open, setOpen] = useState(false)
  const [moving, setMoving] = useState(false)
  const [dropping, setDropping] = useState(false)
  const [asking, setAsking] = useState(false)    // the one-tap "how did it go?" row, right after ticking
  const timer = useFocusTimer()
  // Optimistic status: the checkbox responds instantly; it rolls back if the request fails.
  const [status, setStatus] = useState(task.status)
  useEffect(() => { setStatus(task.status) }, [task.status])
  const setTo = (next: PlanTask['status']) => {
    setStatus(next)
    setAsking(next === 'done' && !task.details?.felt && !task.details?.grade)
    update.mutate({ id: task.id, status: next }, { onError: () => { setStatus(task.status); setAsking(false) } })
  }
  const details = task.details as Details
  const done = status === 'done'
  const skipped = status === 'skipped'
  const gone = Boolean(details.dropped || details.set_aside)
  const canTick = !readOnly && !gone && (late || !skipped)
  const hasDetails = Boolean(details.problems?.length || details.resource || details.how || details.focus_because || details.interview
    || details.covers?.length)

  return (
    <li className="group" data-testid="task-row">
      <div className="flex items-start gap-3 py-2.5">
        <input type="checkbox" checked={done} disabled={!canTick}
          onChange={() => setTo(done ? (late ? 'skipped' : 'todo') : 'done')}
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
            {details.dropped && <Badge>Dropped from the plan</Badge>}
            {details.set_aside && !details.dropped && <Badge>Set aside: missed three times</Badge>}
            {details.missed && !gone && <Badge tone="warning">{details.day_off ? 'Day off: moved' : 'Missed: moved to later days'}</Badge>}
            {details.late && done && <Badge tone="success">Done late</Badge>}
            {done && details.felt === 'hard' && task.kind !== 'review' && <Badge title="Its first review comes sooner">Felt hard</Badge>}
            {task.kind === 'review' && status === 'todo' && details.memory != null && (
              <Badge tone={details.memory < 80 ? 'warning' : 'neutral'} title="Chance you still remember it on this day, from your past reviews">Memory ~{details.memory}%</Badge>
            )}
            {details.drive && <Badge tone="primary">For {details.drive.company}, {formatWeekday(details.drive.date)}</Badge>}
            {timer?.taskId === task.id && <Badge tone="primary"><Timer className="h-3 w-3" aria-hidden /> Timing</Badge>}
            {details.carried_from && status === 'todo' && <Badge tone="primary" data-testid="carried">Moved from {formatWeekday(details.carried_from)}</Badge>}
            {skipped && !details.missed && !gone && <Badge>Skipped</Badge>}
            {details.pinned && <Badge>Moved</Badge>}
          </div>
          {!!details.covers?.length && !open && (
            <p className={cn('mt-1 line-clamp-1 text-xs text-fg-muted', (done || skipped) && 'text-fg-subtle')}>
              Covers: {details.covers.map((c) => c.title).join(' · ')}
            </p>
          )}
          {open && <TaskDetails details={details} />}
          {asking && done && <FeedbackRow task={task} ready={!update.isPending} onClose={() => setAsking(false)} />}
        </div>
        {!readOnly && status === 'todo' && (
          <div className="flex shrink-0 gap-0.5 opacity-100 sm:opacity-0 sm:transition-opacity sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
            {!timer && <IconButton label="Start focus timer" onClick={() => startFocus(task)}><Timer className="h-4 w-4" /></IconButton>}
            <IconButton label="Move to another day" onClick={() => setMoving(true)}><CalendarClock className="h-4 w-4" /></IconButton>
            <IconButton label="Skip" onClick={() => setTo('skipped')}><SkipForward className="h-4 w-4" /></IconButton>
            <IconButton label="Remove from plan" onClick={() => setDropping(true)}><XCircle className="h-4 w-4" /></IconButton>
          </div>
        )}
        {!readOnly && !late && skipped && !details.missed && !gone && (
          <IconButton label="Undo skip" onClick={() => setTo('todo')}><Undo2 className="h-4 w-4" /></IconButton>
        )}
        {!readOnly && late && skipped && details.missed && !gone && (
          <IconButton label="Remove from plan" onClick={() => setDropping(true)}><XCircle className="h-4 w-4" /></IconButton>
        )}
      </div>
      {moving && <MoveDialog task={task} onClose={() => setMoving(false)} />}
      {dropping && <DropDialog task={task} onClose={() => setDropping(false)} />}
    </li>
  )
}

const TIMES = [[0.6, 'less'], [1, 'as planned'], [1.5, 'longer'], [2, 'about double']] as const
const FELT = [['easy', 'Easy'], ['ok', 'OK'], ['hard', 'Hard']] as const
// Reviews: FSRS grades. The next review is planned from this (forgot: in a day or two; easy: much later).
const RECALL = [['again', 'Forgot'], ['hard', 'Hard to recall'], ['good', 'Recalled'], ['easy', 'Easy']] as const

/**
 * "How did it go?" after ticking: one tap for the time it really took, one for how it felt. Each tap is saved
 * straight away; times teach the plan your pace, "hard" adds an early review, "easy" spaces reviews out.
 */
function FeedbackRow({ task, ready, onClose }: { task: PlanTask; ready: boolean; onClose: () => void }) {
  const feedback = useTaskFeedback()
  const review = task.kind === 'review'
  const [minutes, setMinutes] = useState<number | null>(null)
  const [felt, setFelt] = useState<string | null>(null)
  const finished = felt !== null && (review || minutes !== null)
  const round5 = (m: number) => Math.max(5, Math.round(m / 5) * 5)
  const chip = (active: boolean) => cn('rounded-full border px-2.5 py-1 text-xs transition-colors disabled:opacity-50',
    active ? 'border-primary bg-primary-soft text-primary' : 'border-border text-fg-muted hover:border-fg-subtle hover:text-fg')
  return (
    <div className="mt-2 rounded-md bg-subtle px-3 py-2.5" data-testid="task-feedback">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1 space-y-2">
          {!review && (
            <div role="group" aria-label="How long it took" className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs text-fg-muted">Took</span>
              {TIMES.map(([factor, word]) => {
                const value = round5(task.minutes * factor)
                return (
                  <button key={word} type="button" disabled={!ready || feedback.isPending} aria-pressed={minutes === value}
                    className={chip(minutes === value)}
                    onClick={() => { setMinutes(value); feedback.mutate({ id: task.id, actual_minutes: value }) }}>
                    {factor === 1 ? formatMinutes(value) : `${formatMinutes(value)}, ${word}`}
                  </button>
                )
              })}
            </div>
          )}
          <div role="group" aria-label={review ? 'How well you recalled it' : 'How it felt'} className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-xs text-fg-muted">{review ? 'Recall' : 'Felt'}</span>
            {(review ? RECALL : FELT).map(([value, label]) => (
              <button key={value} type="button" disabled={!ready || feedback.isPending} aria-pressed={felt === value}
                className={chip(felt === value)}
                onClick={() => {
                  setFelt(value)
                  feedback.mutate(review ? { id: task.id, recall: value as 'again' } : { id: task.id, felt: value as 'ok' })
                }}>
                {label}
              </button>
            ))}
          </div>
          {finished && !feedback.isPending && !feedback.error && (
            <p className="inline-flex items-center gap-1 text-xs text-success"><Check className="h-3.5 w-3.5" aria-hidden /> {review ? 'Saved. Your next review of this is planned from it.' : 'Saved. Your plan sizes the coming sessions with this.'}</p>
          )}
          {feedback.error && <p className="text-xs text-danger">{feedback.error.message}</p>}
        </div>
        <button type="button" onClick={onClose} aria-label="Close" title="Close"
          className="-mr-1 rounded p-1 text-fg-subtle hover:bg-surface hover:text-fg"><X className="h-3.5 w-3.5" /></button>
      </div>
    </div>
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
      {details.focus_because && <p className="text-fg-muted">{details.focus_because}</p>}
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
            {r.kind === 'video' ? <PlayCircle className="h-3.5 w-3.5" aria-hidden /> : r.kind === 'practice' ? <Code2 className="h-3.5 w-3.5" aria-hidden /> : <BookOpen className="h-3.5 w-3.5" aria-hidden />}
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

function DropDialog({ task, onClose }: { task: PlanTask; onClose: () => void }) {
  const drop = useDropTask()
  return (
    <Dialog open onClose={onClose} title="Remove this from your plan?" description={task.title}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Keep it</Button>
        <Button loading={drop.isPending} onClick={() => drop.mutate(task.id, { onSuccess: onClose })}>Remove</Button>
      </>}>
      <p className="text-sm text-fg-muted">
        {task.kind === 'review'
          ? 'This review counts as done and the next one comes later as usual.'
          : `Its ${formatMinutes(task.minutes)} of work leaves the plan and won't be moved to another day. The rest of the topic stays.`}
      </p>
      {drop.error && <Notice className="mt-3">{drop.error.message}</Notice>}
    </Dialog>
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
        <DatePicker id="move-date" min={isoDate()} value={date} onChange={setDate} />
      </Field>
      {move.error && <Notice className="mt-3">{move.error.message}</Notice>}
    </Dialog>
  )
}
