'use client'

/**
 * The focus timer: start it on a task, and when you finish, the real time is saved with the task (it teaches the
 * plan your pace, like the "took about …" tap). One timer at a time; it survives reloads and page changes
 * (kept in localStorage) and runs in 25-minute blocks with a nudge to take a 5-minute break.
 */
import { useEffect, useState, useSyncExternalStore } from 'react'
import { Check, Pause, Play, Timer, X } from 'lucide-react'

import { Button } from '@/components/ui'
import type { PlanTask } from '@/lib/api/types'
import { cn } from '@/lib/utils'
import { useTaskFeedback, useUpdateTask } from './hooks'

type State = { taskId: string; title: string; planned: number; startedAt: number | null; elapsed: number }

const KEY = 'jadui-focus-timer'
const BLOCK = 25 * 60_000
const listeners = new Set<() => void>()
let state: State | null = null
let loaded = false

function load(): State | null {
  if (!loaded && typeof window !== 'undefined') {
    loaded = true
    try { state = JSON.parse(window.localStorage.getItem(KEY) ?? 'null') } catch { state = null }
  }
  return state
}

function save(next: State | null) {
  state = next
  if (next) window.localStorage.setItem(KEY, JSON.stringify(next))
  else window.localStorage.removeItem(KEY)
  listeners.forEach((l) => l())
}

const elapsedOf = (s: State, now = Date.now()) => s.elapsed + (s.startedAt ? now - s.startedAt : 0)

export function startFocus(task: PlanTask) {
  save({ taskId: task.id, title: task.title, planned: task.minutes, startedAt: Date.now(), elapsed: 0 })
}

export function useFocusTimer() {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) }, load, () => null)
}

function clock(ms: number) {
  const total = Math.floor(ms / 1000)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return `${h ? `${h}:${String(m).padStart(2, '0')}` : m}:${String(s).padStart(2, '0')}`
}

/** The floating bar while a timer runs: time so far against the plan, pause, finish (saves the time), cancel. */
export function FocusBar() {
  const timer = useFocusTimer()
  const update = useUpdateTask()
  const feedback = useTaskFeedback()
  const [now, setNow] = useState(() => Date.now())
  const [error, setError] = useState('')
  useEffect(() => {
    if (!timer?.startedAt) return
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [timer?.startedAt])
  if (!timer) return null
  const elapsed = elapsedOf(timer, now)
  const inBlock = elapsed % (BLOCK + 5 * 60_000)
  const onBreak = inBlock >= BLOCK && elapsed > 0
  const over = elapsed > timer.planned * 60_000
  const running = timer.startedAt !== null
  const finish = () => {
    const minutes = Math.max(1, Math.round(elapsedOf(timer) / 60_000))
    update.mutate({ id: timer.taskId, status: 'done' }, {
      onSuccess: () => feedback.mutate({ id: timer.taskId, actual_minutes: Math.min(minutes, 600) }, {
        onSuccess: () => save(null), onError: (e) => setError(e.message) }),
      onError: (e) => setError(e.message),
    })
  }
  return (
    <div role="region" aria-label="Focus timer" data-testid="focus-bar"
      className="fixed inset-x-4 bottom-20 z-40 mx-auto max-w-md rounded-xl border border-border bg-surface p-3 shadow-lg sm:bottom-4">
      <div className="flex items-center gap-3">
        <span className={cn('grid h-9 w-9 shrink-0 place-items-center rounded-full', running ? 'bg-primary-soft text-primary' : 'bg-subtle text-fg-muted')}>
          <Timer className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={timer.title}>{timer.title}</p>
          <p className="text-xs text-fg-muted">
            <span className={cn('tabular font-semibold', over ? 'text-warning' : 'text-fg')} data-testid="focus-clock">{clock(elapsed)}</span>
            {' '}of {timer.planned} min planned
            {running && onBreak && <span className="text-primary"> · 25 minutes done: take a 5-minute break</span>}
            {!running && ' · paused'}
          </p>
        </div>
        <button type="button" onClick={() => save(running ? { ...timer, elapsed, startedAt: null } : { ...timer, startedAt: Date.now() })}
          aria-label={running ? 'Pause' : 'Resume'} title={running ? 'Pause' : 'Resume'} className="rounded p-1.5 text-fg-muted hover:bg-subtle hover:text-fg">
          {running ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </button>
        <Button size="sm" onClick={finish} loading={update.isPending || feedback.isPending} data-testid="focus-finish">
          <Check className="h-3.5 w-3.5" aria-hidden /> Done
        </Button>
        <button type="button" onClick={() => save(null)} aria-label="Stop without saving" title="Stop without saving"
          className="rounded p-1.5 text-fg-subtle hover:bg-subtle hover:text-fg"><X className="h-4 w-4" /></button>
      </div>
      {error && <p className="mt-2 text-xs text-danger">{error}</p>}
    </div>
  )
}
