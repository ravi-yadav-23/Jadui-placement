'use client'

import Link from 'next/link'
import { useState } from 'react'
import { CalendarOff, History, Moon } from 'lucide-react'

import { Button, Card, Dialog, Notice } from '@/components/ui'
import type { CatchUp, PlanTask } from '@/lib/api/types'
import { formatDay, formatMinutes } from '@/lib/utils'
import { useCatchUpSeen, useDayOff, useDropMissed } from '../hooks'
import { useAuth } from '@/features/auth/AuthProvider'

function range(first: string, last: string) {
  return first === last ? formatDay(first) : `${formatDay(first)} – ${formatDay(last)}`
}

/**
 * Missed work never disappears silently: this says what was missed, that it was moved into the coming days
 * (spread out, never piled on one day), and whether the plan still fits.
 */
export function CatchUpCard({ catchUp, onTrack, compact = false }: { catchUp: CatchUp; onTrack?: boolean; compact?: boolean }) {
  const { demo } = useAuth()
  const seen = useCatchUpSeen()
  const drop = useDropMissed()
  const [confirmDrop, setConfirmDrop] = useState(false)
  if (demo) return null   // its buttons change the plan
  const tasks = `${catchUp.missed_tasks} task${catchUp.missed_tasks === 1 ? '' : 's'}`
  const title = catchUp.day_off
    ? `Day off: ${tasks} moved`
    : `You missed ${tasks} (${formatMinutes(catchUp.missed_minutes)}) on ${range(catchUp.first_day, catchUp.last_day)}`
  const where = catchUp.moved_tasks && catchUp.first_moved && catchUp.last_moved
    ? `They're spread over ${range(catchUp.first_moved, catchUp.last_moved)}, marked "Moved from", next to your normal work. No single day gets more than your hours.`
    : 'The unfinished topics are back in your plan from today, spread over the coming days.'
  return (
    <Card className="border-warning/40 bg-warning-soft/40 p-4 sm:p-5" data-testid="catch-up">
      <div className="flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-warning-soft text-warning">
          <History className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{title}</p>
          <p className="mt-0.5 text-sm text-fg-muted">{where}</p>
          {catchUp.set_aside > 0 && (
            <p className="mt-1 text-sm text-fg-muted">
              {catchUp.set_aside} of them had already been moved twice, so they were set aside instead of piling up again.
            </p>
          )}
          {onTrack === false && !compact && (
            <p className="mt-1 text-sm text-fg-muted">
              Your plan is now behind. Add a little time or move your target date in{' '}
              <Link href="/dashboard/planner/setup" className="font-medium text-primary hover:underline">Edit answers</Link>,
              or let the weekly check-in lower the load.
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => seen.mutate()} loading={seen.isPending}>Got it</Button>
            {!compact && !catchUp.day_off && catchUp.missed_tasks > catchUp.set_aside && (
              <Button size="sm" variant="ghost" onClick={() => setConfirmDrop(true)} data-testid="drop-missed">Drop the missed work</Button>
            )}
            {compact && <Link href="/dashboard/planner" className="inline-flex h-8 items-center px-2 text-sm font-medium text-primary hover:underline">See the moved tasks</Link>}
          </div>
        </div>
      </div>
      <Dialog open={confirmDrop} onClose={() => setConfirmDrop(false)} title="Drop the missed work?"
        description="It leaves your plan and won't be moved to later days. Everything you've done stays."
        footer={<>
          <Button variant="secondary" onClick={() => setConfirmDrop(false)}>Keep it</Button>
          <Button loading={drop.isPending} onClick={() => drop.mutate(undefined, { onSuccess: () => setConfirmDrop(false) })}>Drop it</Button>
        </>}>
        <p className="text-sm text-fg-muted">Useful when you&apos;ve covered it some other way, or it no longer matters for your target. Your coming days get lighter.</p>
        {drop.error && <Notice className="mt-3">{drop.error.message}</Notice>}
      </Dialog>
    </Card>
  )
}

/** Moves today's open tasks to the coming days, after a confirm. */
export function DayOffButton({ tasks }: { tasks: PlanTask[] }) {
  const [open, setOpen] = useState(false)
  const dayOff = useDayOff()
  const left = tasks.filter((t) => t.status === 'todo')
  if (!left.length) return null
  const minutes = left.reduce((s, t) => s + t.minutes, 0)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} data-testid="day-off"
        className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-fg-muted hover:bg-subtle hover:text-fg">
        <CalendarOff className="h-3.5 w-3.5" aria-hidden /> Can&apos;t study today
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Take today off?"
        description={`Your ${left.length} open task${left.length === 1 ? '' : 's'} (${formatMinutes(minutes)}) move to the coming days. Finished work stays.`}
        footer={<>
          <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
          <Button loading={dayOff.isPending} onClick={() => dayOff.mutate(undefined, { onSuccess: () => setOpen(false) })}>
            <Moon className="h-4 w-4" aria-hidden /> Move today&apos;s tasks
          </Button>
        </>}>
        <p className="text-sm text-fg-muted">The plan spreads them over the next days by your usual hours. If that pushes your plan behind, you&apos;ll see what would fix it.</p>
        {dayOff.error && <Notice className="mt-3">{dayOff.error.message}</Notice>}
      </Dialog>
    </>
  )
}
