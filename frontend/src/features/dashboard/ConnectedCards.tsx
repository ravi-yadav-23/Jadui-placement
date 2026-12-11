'use client'

/**
 * Today-page cards that tie the pillars together: where you are on the road to your target date, how much you
 * actually studied, how each subject is going next to its interview score, and insights with a one-click question
 * for the coach. All numbers come from the API (computed by rules on the server; no AI on this page).
 */
import Link from 'next/link'
import { AlertTriangle, ArrowRight, CheckCircle2, Lightbulb, MessageSquare } from 'lucide-react'

import { Badge, Card, CardHeader, Progress } from '@/components/ui'
import { useCoach } from '@/features/coach/CoachPanel'
import type { HeatDay, Insight, Journey, SubjectProgress } from '@/lib/api/types'
import { cn, formatDay, formatMinutes, isoDate, scoreTone } from '@/lib/utils'
import { forecastDetail, forecastLabel } from '@/features/planner/components/LiveCards'

const INSIGHT_ICON = { success: CheckCircle2, warning: AlertTriangle, info: Lightbulb } as const
const INSIGHT_TONE = { success: 'text-success', warning: 'text-warning', info: 'text-primary' } as const

export function InsightsRow({ insights }: { insights: Insight[] }) {
  const { ask } = useCoach()
  if (!insights.length) return null
  // One insight runs the full width as a single row; two or three share the row equally.
  const single = insights.length === 1
  return (
    <section aria-label="Insights" className={cn('grid gap-3', insights.length === 2 ? 'md:grid-cols-2' : !single && 'md:grid-cols-3')} data-testid="insights">
      {insights.map((insight) => {
        const Icon = INSIGHT_ICON[insight.tone]
        return (
          <Card key={insight.title} className={cn('flex flex-col p-4', single && 'md:flex-row md:items-center md:gap-6')}>
            <div className="flex items-start gap-2.5">
              <Icon className={cn('mt-0.5 h-4 w-4 shrink-0', INSIGHT_TONE[insight.tone])} aria-hidden />
              <div className="min-w-0">
                <p className="text-sm font-medium leading-snug">{insight.title}</p>
                <p className="mt-1 text-sm text-fg-muted">{insight.text}</p>
              </div>
            </div>
            <div className={cn('mt-auto flex items-center gap-3 pl-[26px] pt-3 text-sm', single && 'md:ml-auto md:mt-0 md:shrink-0 md:pl-0 md:pt-0')}>
              <button type="button" onClick={() => ask(insight.ask)} data-testid="insight-ask" data-question={insight.ask}
                className="inline-flex items-center gap-1.5 font-medium text-primary hover:underline">
                <MessageSquare className="h-3.5 w-3.5" aria-hidden /> Ask coach
              </button>
              {insight.href && (
                <Link href={insight.href} className="inline-flex items-center gap-1 text-fg-muted hover:text-fg">
                  Open <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              )}
            </div>
          </Card>
        )
      })}
    </section>
  )
}

const DAY = 86_400_000
const time = (iso: string) => new Date(`${iso}T00:00:00`).getTime()

export function JourneyCard({ journey }: { journey: Journey }) {
  const span = Math.max(time(journey.target_date) - time(journey.start_date) + DAY, DAY)
  // Each phase's share of the whole road (end day included), so the bar, the labels and "today" line up.
  const widths = journey.phases.map((p) => Math.max(((time(p.end) - time(p.start) + DAY) / span) * 100, 3))
  const ahead = journey.done_percent >= journey.time_percent
  return (
    <Card className="p-5" data-testid="journey">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-md font-semibold">Your road to {formatDay(journey.target_date)}</h2>
        {journey.target_date < isoDate()
          ? <Link href="/dashboard/planner" className="text-sm font-medium text-primary hover:underline">Plan ended: see what&apos;s next</Link>
          : <p className="text-sm text-fg-muted"><span className="tabular font-semibold text-fg">{journey.days_left}</span> {journey.days_left === 1 ? 'day' : 'days'} left</p>}
      </div>

      <div className="relative mt-4">
        <div className="flex h-2.5 overflow-hidden rounded-full bg-subtle">
          {journey.phases.map((phase, i) => {
            const width = widths[i]
            return <div key={phase.name} title={`${phase.name}: ${formatDay(phase.start)} – ${formatDay(phase.end)}`}
              className={cn('h-full border-r-2 border-surface last:border-r-0', phase.current ? 'bg-primary' : 'bg-primary/25')}
              style={{ width: `${width}%` }} />
          })}
        </div>
        <div className="absolute -top-1 h-[18px] w-0.5 rounded bg-fg" style={{ left: `${journey.time_percent}%` }}
          title="Today" aria-hidden />
      </div>
      <ol className="mt-2 flex text-xs text-fg-subtle">
        {journey.phases.map((phase, i) => (
          <li key={phase.name} style={{ width: `${widths[i]}%` }} title={phase.name}
            className={cn('truncate pr-2', phase.current && 'font-medium text-fg')}>{phase.name}</li>
        ))}
      </ol>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div>
          <div className="flex justify-between text-sm"><span className="text-fg-muted">Time passed</span><span className="tabular">{journey.time_percent}%</span></div>
          <Progress value={journey.time_percent} tone="neutral" className="mt-1.5" label="Time passed" />
        </div>
        <div>
          <div className="flex justify-between text-sm"><span className="text-fg-muted">Plan done</span><span className="tabular">{journey.done_percent}%</span></div>
          <Progress value={journey.done_percent} tone={ahead ? 'success' : 'warning'} className="mt-1.5" label="Plan done" />
        </div>
      </div>
      {journey.forecast ? (
        <p className={cn('mt-3 text-sm', journey.forecast.status === 'behind' ? 'text-warning' : 'text-fg-muted')} data-testid="journey-forecast"
          title={forecastDetail(journey.forecast)}>
          <span className="font-medium">{forecastLabel(journey.forecast)}.</span>{' '}
          <span className="text-xs text-fg-subtle">
            {journey.forecast.basis === 'recent' ? `From your last two weeks, about ${journey.forecast.minutes_per_day} min a day.` : 'From your planned hours; your real pace counts after a week.'}
          </span>
        </p>
      ) : (
        <p className="mt-3 text-xs text-fg-subtle">
          {ahead ? 'You are ahead of the clock. Keep the pace.' : 'Plan done is behind time passed: the coach can help you cut or move work.'}
        </p>
      )}
    </Card>
  )
}

function level(minutes: number) {
  if (minutes <= 0) return 'bg-subtle'
  if (minutes <= 30) return 'bg-primary/25'
  if (minutes <= 60) return 'bg-primary/45'
  if (minutes <= 120) return 'bg-primary/70'
  return 'bg-primary'
}

/** GitHub-style grid: one column per week (Monday on top), one square per day, darker = more minutes studied. */
export function StudyHeatmap({ days }: { days: HeatDay[] }) {
  if (!days.length) return null
  const weeks: HeatDay[][] = []
  days.forEach((day, i) => { (weeks[Math.floor(i / 7)] ??= []).push(day) })
  const total = days.reduce((sum, d) => sum + d.minutes, 0)
  const active = days.filter((d) => d.minutes > 0).length
  const best = days.reduce((top, d) => (d.minutes > top.minutes ? d : top), days[0])
  const month = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { month: 'short' })

  return (
    <Card data-testid="heatmap">
      <CardHeader title="Study activity"
        description={total ? `${formatMinutes(total)} in the last 12 weeks · ${active} active days${best.minutes ? ` · best day ${formatMinutes(best.minutes)}` : ''}`
          : 'Finished study tasks show up here, one square per day.'} />
      <div className="px-5 py-4">
        <div className="flex gap-1 sm:gap-1.5">
          {weeks.map((week, w) => (
            <div key={w} className="flex min-w-0 max-w-[34px] flex-1 flex-col gap-1 sm:gap-1.5">
              <span className="h-3.5 whitespace-nowrap text-[10px] leading-3 text-fg-subtle">
                {w === 0 || month(week[0].date) !== month(weeks[w - 1][0].date) ? month(week[0].date) : ''}
              </span>
              {week.map((day) => (
                <span key={day.date} className={cn('aspect-square w-full rounded-[3px]', level(day.minutes))}
                  title={`${new Date(`${day.date}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })}: ${day.minutes ? formatMinutes(day.minutes) : 'no study'}`} />
              ))}
            </div>
          ))}
        </div>
        <div className="mt-3 flex items-center justify-end gap-1 text-[11px] text-fg-subtle" aria-hidden>
          Less {[0, 20, 50, 90, 150].map((m) => <span key={m} className={cn('h-2.5 w-2.5 rounded-[2px]', level(m))} />)} More
        </div>
      </div>
    </Card>
  )
}

export function SubjectsCard({ subjects }: { subjects: SubjectProgress[] }) {
  const { ask } = useCoach()
  if (!subjects.length) return null
  return (
    <Card data-testid="subjects">
      <CardHeader title="Subjects" description="Study done in your plan, next to your mock-interview score." />
      <ul className="space-y-3.5 px-5 py-4">
        {subjects.slice(0, 8).map((s) => {
          const percent = Math.round((100 * s.done_minutes) / Math.max(s.planned_minutes, 1))
          return (
            <li key={s.subject}>
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="font-medium">{s.label}</span>
                <span className="flex items-center gap-2">
                  {s.interview_score != null && (
                    <button type="button" onClick={() => ask(`My ${s.label} interview score is ${s.interview_score}. What should I study to raise it?`)}
                      title="Ask the coach about this score">
                      <Badge tone={scoreTone(s.interview_score)}>Interview {s.interview_score}</Badge>
                    </button>
                  )}
                  <span className="tabular text-xs text-fg-muted">{formatMinutes(s.done_minutes)} / {formatMinutes(s.planned_minutes)}</span>
                </span>
              </div>
              <Progress value={percent} className="mt-1.5" label={`${s.label} progress`} />
            </li>
          )
        })}
      </ul>
    </Card>
  )
}
