'use client'

import { CalendarPlus, Clock, Flag, Scale } from 'lucide-react'

import { Button, ButtonLink, Card, Notice } from '@/components/ui'
import type { PlanDetail } from '@/lib/api/types'
import { formatDay, formatMinutes, isoDate } from '@/lib/utils'
import { addDays, useAdjustPlan, useFitSeen } from '../hooks'

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

/**
 * When the work no longer fits before the target date, say what doesn't fit and offer the ways out as buttons,
 * instead of quietly leaving topics out.
 */
export function FitCard({ plan }: { plan: PlanDetail }) {
  const adjust = useAdjustPlan()
  const seen = useFitSeen()
  const f = plan.feasibility
  const must = f.must_left ?? []
  const cut = (f.cut ?? []).filter((t) => !must.includes(t))
  const names = [...must, ...cut]
  const title = must.length
    ? `${plural(must.length, 'must-have topic')} won't fit before ${formatDay(plan.target_date)}`
    : `${plural(cut.length, 'topic')} ${cut.length === 1 ? "doesn't" : "don't"} fit in your time`
  const busy = adjust.isPending || seen.isPending
  return (
    <Card className="border-warning/40 p-4 sm:p-5" data-testid="fit-card">
      <div className="flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-warning-soft text-warning">
          <Scale className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{title}</p>
          <p className="mt-0.5 text-sm text-fg-muted">
            {names.slice(0, 5).join(', ')}{names.length > 5 ? `, and ${names.length - 5} more` : ''}. Pick what to do; your progress stays either way.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {f.extra_minutes_per_day ? (
              <Button size="sm" disabled={busy} loading={adjust.isPending && adjust.variables?.add_minutes_per_day != null}
                onClick={() => adjust.mutate({ add_minutes_per_day: f.extra_minutes_per_day! })}>
                <Clock className="h-3.5 w-3.5" aria-hidden /> Study {formatMinutes(f.extra_minutes_per_day)} more a day
              </Button>
            ) : null}
            {f.later_target && (
              <Button size="sm" variant={f.extra_minutes_per_day ? 'secondary' : 'primary'} disabled={busy}
                loading={adjust.isPending && adjust.variables?.target_date != null}
                onClick={() => adjust.mutate({ target_date: f.later_target! })}>
                <CalendarPlus className="h-3.5 w-3.5" aria-hidden /> Move the date to {formatDay(f.later_target)}
              </Button>
            )}
            <Button size="sm" variant="ghost" disabled={busy} loading={seen.isPending} onClick={() => seen.mutate()}>
              Leave {names.length === 1 ? 'it' : 'them'} out
            </Button>
          </div>
          {(adjust.error || seen.error) && <Notice className="mt-3">{(adjust.error ?? seen.error)!.message}</Notice>}
        </div>
      </div>
    </Card>
  )
}

/** Once the target date has passed: what the plan added up to, and what next (more time, or a new plan). */
export function PlanEndCard({ plan }: { plan: PlanDetail }) {
  const adjust = useAdjustPlan()
  const end = plan.ended!
  const today = isoDate()
  const extend = (days: number) => adjust.mutate({ target_date: addDays(today, days) })
  return (
    <Card className="border-primary/40 p-5" data-testid="plan-ended">
      <div className="flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary">
          <Flag className="h-4 w-4" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">Your plan reached its target date, {formatDay(plan.target_date)}</p>
          <ul className="mt-2 grid gap-2 text-sm sm:grid-cols-3">
            <li><span className="tabular text-lg font-semibold">{formatMinutes(end.studied_minutes)}</span><span className="block text-xs text-fg-subtle">studied</span></li>
            <li><span className="tabular text-lg font-semibold">{end.topics_done} of {end.topics_total}</span><span className="block text-xs text-fg-subtle">topics finished</span></li>
            <li>
              <span className="tabular text-lg font-semibold">{end.mock_interviews}</span>
              <span className="block text-xs text-fg-subtle">mock interviews{end.best_score != null ? `, best ${end.best_score}/100` : ''}</span>
            </li>
          </ul>
          <p className="mt-3 text-sm text-fg-muted">
            {end.topics_done < end.topics_total
              ? 'Some topics are still open. Give yourself more time and the plan picks up where you are, or start a new plan for your next goal.'
              : 'Every topic is done. Keep revising with a few more weeks, or start a new plan for your next goal.'}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" disabled={adjust.isPending} onClick={() => extend(14)}>Add 2 more weeks</Button>
            <Button size="sm" variant="secondary" disabled={adjust.isPending} onClick={() => extend(28)}>Add 4 weeks</Button>
            <ButtonLink size="sm" variant="ghost" href="/dashboard/planner/setup?fresh=1">Start a new plan</ButtonLink>
          </div>
          {adjust.error && <Notice className="mt-3">{adjust.error.message}</Notice>}
        </div>
      </div>
    </Card>
  )
}
