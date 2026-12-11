'use client'

import { Gauge, LifeBuoy, Sparkles } from 'lucide-react'

import { Badge, Button, Card, CardHeader, Notice } from '@/components/ui'
import type { PlanDetail, PlanForecast } from '@/lib/api/types'
import { formatDay, formatMinutes } from '@/lib/utils'
import { useCatchUpMode, useChangesSeen } from '../hooks'

/** The header badge: when you'll finish at your real pace (falls back to the plan's own fit check). */
export function ForecastBadge({ plan }: { plan: PlanDetail }) {
  const f = plan.forecast
  if (plan.ended) return <Badge className="ml-1">Ended</Badge>
  if (!f) return plan.feasibility.on_track
    ? <Badge tone="success" className="ml-1">On track</Badge>
    : <Badge tone="warning" className="ml-1">Behind</Badge>
  return <Badge tone={f.status === 'behind' ? 'warning' : 'success'} className="ml-1" data-testid="forecast-badge"
    title={forecastDetail(f)}>{forecastLabel(f)}</Badge>
}

export function forecastLabel(f: PlanForecast) {
  if (f.status === 'behind') {
    if (f.days_off == null || f.finish_date == null) return 'Behind: no study lately'
    return f.days_off >= 14 ? `About ${Math.round(f.days_off / 7)} weeks behind` : `${f.days_off} days behind`
  }
  if (f.status === 'ahead') return `Ahead: topics done by ${formatDay(f.finish_date ?? f.learning_end)}`
  return `On track for ${formatDay(f.finish_date ?? f.learning_end)}`
}

export function forecastDetail(f: PlanForecast) {
  const pace = f.basis === 'recent'
    ? `At your pace over the last two weeks (about ${f.minutes_per_day} min a day)`
    : `At your planned hours (about ${f.minutes_per_day} min a day; your real pace counts after a week)`
  return `${pace}, the topics are done by ${f.finish_date ? formatDay(f.finish_date) : 'no date yet'}. The plan needs them by ${formatDay(f.learning_end)}, before the final revision.`
}

/** "Your plan changed": what the last re-plans moved, added or closed, and why. Shown until dismissed. */
export function ChangesCard({ plan }: { plan: PlanDetail }) {
  const seen = useChangesSeen()
  const changes = plan.changes!
  return (
    <Card className="p-4 sm:p-5" data-testid="changes-card">
      <div className="flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary">
          <Sparkles className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">Your plan changed</p>
          <ul className="mt-1.5 space-y-1 text-sm text-fg-muted">
            {changes.notes.map((n) => (
              <li key={n} className="flex gap-2"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-fg-subtle" aria-hidden />{n}</li>
            ))}
          </ul>
          <Button size="sm" variant="secondary" className="mt-3" loading={seen.isPending} onClick={() => seen.mutate(undefined)}>Got it</Button>
          {seen.error && <Notice className="mt-3">{seen.error.message}</Notice>}
        </div>
      </div>
    </Card>
  )
}

const OFFER = {
  new_week: ['New week, fresh start', 'Last week had missed work. Spend this week catching up: no new topics, overdue reviews (the most forgotten first) and the topics you started.'],
  behind: ['You’re behind at your current pace', 'A catch-up week pauses new topics, so the reviews and half-done topics get finished first. You can end it any time.'],
  missed: ['Missed work is piling up', 'A catch-up week pauses new topics for 7 days, so your study time goes to what you started and to overdue reviews.'],
} as const

/** The catch-up week: offered when you're behind or missed days (and every Monday after a missed week), or the
 * notice while it's on. */
export function CatchUpWeekCard({ plan }: { plan: PlanDetail }) {
  const mode = useCatchUpMode()
  if (plan.catch_up_mode) {
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-primary/30 bg-primary-soft px-3 py-2.5 text-sm text-primary-soft-fg" data-testid="catch-up-week-on">
        <LifeBuoy className="h-4 w-4 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="font-medium">Catch-up week until {formatDay(plan.catch_up_mode.until)}.</span>{' '}
          No new topics; reviews and topics you started come first.
        </span>
        <Button size="sm" variant="ghost" loading={mode.isPending} onClick={() => mode.mutate(false)}>End it now</Button>
        {mode.error && <p className="w-full text-xs text-danger">{mode.error.message}</p>}
      </div>
    )
  }
  const offer = plan.catch_up_offer ? OFFER[plan.catch_up_offer] : null
  if (!offer) return null
  return (
    <Card className="border-primary/40 p-4 sm:p-5" data-testid="catch-up-offer">
      <div className="flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary">
          <LifeBuoy className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{offer[0]}</p>
          <p className="mt-0.5 text-sm text-fg-muted">{offer[1]}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" disabled={mode.isPending} loading={mode.isPending && mode.variables} onClick={() => mode.mutate(true)}>Start a catch-up week</Button>
            <Button size="sm" variant="ghost" disabled={mode.isPending} loading={mode.isPending && !mode.variables} onClick={() => mode.mutate(false)}>Not this week</Button>
          </div>
          {mode.error && <Notice className="mt-3">{mode.error.message}</Notice>}
        </div>
      </div>
    </Card>
  )
}

/** Progress tab: what the plan learned from your "took about ..." taps. */
export function PaceCard({ plan }: { plan: PlanDetail }) {
  const pace = plan.pace ?? []
  return (
    <Card data-testid="pace-card">
      <CardHeader title="What the plan learned about you"
        description="From the time you tap after ticking a task. Sessions for each subject are sized to your real pace." />
      <div className="p-5">
        {pace.length === 0 ? (
          <p className="flex items-start gap-2 text-sm text-fg-muted">
            <Gauge className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            Nothing yet: so far your tasks take about as long as planned. After ticking a task, tap how long it really took.
          </p>
        ) : (
          <ul className="space-y-2 text-sm">
            {pace.map((p) => (
              <li key={p.subject} className="flex items-center justify-between gap-3">
                <span>{p.label}</span>
                <span className="tabular text-fg-muted">
                  {p.factor > 1 ? `takes you ${Math.round((p.factor - 1) * 100)}% longer` : `${Math.round((1 - p.factor) * 100)}% quicker than planned`}
                </span>
              </li>
            ))}
          </ul>
        )}
        {plan.forecast && <p className="mt-4 text-xs text-fg-subtle">{forecastDetail(plan.forecast)}</p>}
      </div>
    </Card>
  )
}

/** Progress tab: planned vs real time, from the focus timer and the "took about …" taps. */
export function TimeLogCard({ plan }: { plan: PlanDetail }) {
  const log = plan.time_log
  if (!log) return null
  const diff = log.actual_minutes - log.planned_minutes
  return (
    <Card data-testid="time-log">
      <CardHeader title="Planned vs real time, last 14 days"
        description={`${log.tasks} task${log.tasks === 1 ? '' : 's'} timed: ${formatMinutes(log.actual_minutes)} real against ${formatMinutes(log.planned_minutes)} planned (${diff >= 0 ? `${formatMinutes(diff)} more` : `${formatMinutes(-diff)} less`}).`} />
      <ul className="space-y-3 p-5">
        {(log.by_subject ?? []).map((row) => {
          const planned = Number(row.planned_minutes), actual = Number(row.actual_minutes)
          const max = Math.max(planned, actual, 1)
          return (
            <li key={String(row.subject)}>
              <div className="flex justify-between text-sm"><span>{String(row.label)}</span>
                <span className="tabular text-fg-muted">{formatMinutes(actual)} real / {formatMinutes(planned)} planned</span></div>
              <div className="mt-1.5 space-y-1" aria-hidden>
                <div className="h-1.5 rounded-full bg-fg-subtle/40" style={{ width: `${(planned / max) * 100}%` }} />
                <div className="h-1.5 rounded-full bg-primary" style={{ width: `${(actual / max) * 100}%` }} />
              </div>
            </li>
          )
        })}
      </ul>
      <p className="px-5 pb-4 text-xs text-fg-subtle">Grey: planned. Green: real. Start the focus timer on a task to record its real time.</p>
    </Card>
  )
}

export const MASTERY = {
  not_started: ['neutral', 'Not started'], learning: ['primary', 'Learning'], familiar: ['neutral', 'Familiar'],
  proficient: ['primary', 'Proficient'], mastered: ['success', 'Mastered'],
} as const
