'use client'

import Link from 'next/link'
import { useState, type ReactNode } from 'react'
import { ArrowDownRight, ArrowUpRight, Clock, Flame, Mic } from 'lucide-react'

import { Card, CardHeader } from '@/components/ui'
import type { DashboardOverview, InterviewPoint, WeekStudy } from '@/lib/api/types'
import { cn, formatDay, formatMinutes, scoreTone } from '@/lib/utils'

/*
 * Dashboard charts. One accent (primary) for "done / you", a neutral track for "planned"; status colours only for
 * scores (good / warning / danger, always with the number next to them). Thin marks, hairline grid, hover tooltip
 * on every mark, numbers in text colours.
 */

const TONE_STROKE: Record<'success' | 'warning' | 'danger', string> = {
  success: 'rgb(var(--success))', warning: 'rgb(var(--warning))', danger: 'rgb(var(--danger))',
}

/** A ring meter for one 0-100 value. The number in the middle is the reading; the ring only frames it. */
export function Ring({ value, size = 56, stroke = 5, label }: { value: number | null; size?: number; stroke?: number; label: string }) {
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const pct = value === null ? 0 : Math.max(0, Math.min(100, value)) / 100
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={value === null ? `${label}: no data yet` : `${label}: ${value} out of 100`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(var(--subtle))" strokeWidth={stroke} />
      {value !== null && (
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={TONE_STROKE[scoreTone(value)]} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} className="transition-[stroke-dasharray] duration-700" />
      )}
      <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" className="fill-fg text-[15px] font-semibold tabular">{value ?? '–'}</text>
    </svg>
  )
}

function Tile({ icon, label, children, hint, href, testid }: { icon: ReactNode; label: string; children: ReactNode; hint?: ReactNode; href?: string; testid?: string }) {
  const body = (
    <Card className={cn('flex h-full items-center gap-3.5 p-3.5 transition-colors sm:p-4', href && 'hover:border-border-strong/60')} data-testid={testid}>
      <span className="hidden shrink-0 sm:block">{icon}</span>
      <div className="min-w-0">
        <p className="text-xs font-medium text-fg-muted">{label}</p>
        <div className="mt-0.5">{children}</div>
        {hint && <p className="mt-0.5 truncate text-xs text-fg-subtle">{hint}</p>}
      </div>
    </Card>
  )
  return href ? <Link href={href} className="block h-full rounded-lg">{body}</Link> : body
}

function IconDot({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn('grid h-10 w-10 shrink-0 place-items-center rounded-full', className)}>{children}</span>
}

/** The four numbers that matter today: readiness, streak, this week's study time, latest mock interview. */
export function KpiRow({ data }: { data: DashboardOverview }) {
  const t = data.today
  const scores = data.interviews ?? []
  const last = scores.at(-1)
  const prev = scores.at(-2)
  const delta = last && prev ? last.score - prev.score : null
  const weekPct = t.week_planned_minutes ? Math.round((100 * t.week_done_minutes) / t.week_planned_minutes) : null
  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4" data-testid="kpis">
      <Tile icon={<Ring value={data.readiness.score} label="Readiness" />} label="Readiness" testid="kpi-readiness"
        hint={data.readiness.score === null ? 'Needs two parts with data' : 'Resume, interviews, plan, gaps'}>
        <p className="tabular text-xl font-semibold">{data.readiness.score ?? '–'}<span className="text-sm font-normal text-fg-subtle"> / 100</span></p>
      </Tile>
      <Tile icon={<IconDot className={t.streak_days ? 'bg-warning-soft text-warning' : 'bg-subtle text-fg-subtle'}><Flame className="h-5 w-5" aria-hidden /></IconDot>}
        label="Study streak" hint={t.has_plan
          ? (t.streak_days ? `Rest days don't count · ${t.streak_skips_left ?? 2} skip ${(t.streak_skips_left ?? 2) === 1 ? 'day' : 'days'} left this week` : 'Finish a task today to start one')
          : 'Starts with your plan'}>
        <p className="tabular text-xl font-semibold">{t.streak_days} <span className="text-sm font-normal text-fg-subtle">{t.streak_days === 1 ? 'day' : 'days'}</span></p>
      </Tile>
      <Tile icon={<IconDot className="bg-primary-soft text-primary"><Clock className="h-5 w-5" aria-hidden /></IconDot>} label="This week" href={t.has_plan ? '/dashboard/planner' : undefined}
        hint={t.has_plan ? <>of {formatMinutes(t.week_planned_minutes)} planned{t.on_track === false && <span className="text-warning"> · behind</span>}</> : 'No plan yet'}>
        <p className="tabular text-xl font-semibold">{formatMinutes(t.week_done_minutes)}{weekPct !== null && <span className="ml-1.5 text-sm font-normal text-fg-subtle">{weekPct}%</span>}</p>
      </Tile>
      <Tile icon={<IconDot className="bg-subtle text-fg-muted"><Mic className="h-5 w-5" aria-hidden /></IconDot>} label="Last mock interview" href="/dashboard/interview"
        hint={last ? `${scores.length} recent · ${formatDay(last.at)}` : 'Take one: 10 minutes'}>
        <p className="tabular flex items-center gap-1.5 text-xl font-semibold">
          {last ? last.score : '–'}{last && <span className="text-sm font-normal text-fg-subtle">/ 100</span>}
          {delta !== null && delta !== 0 && (
            <span className={cn('inline-flex items-center text-xs font-medium', delta > 0 ? 'text-success' : 'text-danger')}>
              {delta > 0 ? <ArrowUpRight className="h-3.5 w-3.5" aria-hidden /> : <ArrowDownRight className="h-3.5 w-3.5" aria-hidden />}
              {delta > 0 ? '+' : ''}{delta}
            </span>
          )}
        </p>
      </Tile>
    </div>
  )
}

function niceMax(value: number, step: number) {
  return Math.max(step, Math.ceil(value / step) * step)
}

/** Planned vs done study time per week (8 weeks). Done is the bar; planned is the quiet track behind it. */
export function WeeklyStudyChart({ weeks }: { weeks: WeekStudy[] }) {
  const [hover, setHover] = useState<number | null>(null)
  if (!weeks.length) return null
  const maxHours = niceMax(Math.max(...weeks.map((w) => Math.max(w.planned_minutes, w.done_minutes))) / 60, 2)
  const ticks = [0, maxHours / 2, maxHours]
  const total = weeks.reduce((s, w) => s + w.done_minutes, 0)
  const planned = weeks.slice(0, -1).reduce((s, w) => s + w.planned_minutes, 0)
  const doneBefore = weeks.slice(0, -1).reduce((s, w) => s + w.done_minutes, 0)
  return (
    <Card data-testid="weekly-chart">
      <CardHeader title="Study time per week" description={total ? `${formatMinutes(total)} in 8 weeks${planned ? ` · ${Math.round((100 * doneBefore) / planned)}% of planned time done (past weeks)` : ''}` : 'Tick tasks in your plan and your weeks fill in here.'}
        action={<div className="flex items-center gap-3 text-xs text-fg-muted" aria-hidden>
          <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-primary" />Done</span>
          <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-subtle ring-1 ring-inset ring-border" />Planned</span>
        </div>} />
      <div className="px-5 pb-4 pt-5">
        <div className="relative flex h-40 gap-2 pl-8 sm:gap-3">
          {ticks.map((h) => (
            <div key={h} className="pointer-events-none absolute inset-x-0 flex items-center" style={{ bottom: `${(h / maxHours) * 100}%`, transform: 'translateY(50%)' }}>
              <span className="tabular w-7 pr-1 text-right text-[10px] text-fg-subtle">{h}h</span>
              <span className="h-px flex-1 bg-border" />
            </div>
          ))}
          {weeks.map((w, i) => {
            const plannedPct = (w.planned_minutes / 60 / maxHours) * 100
            const donePct = (w.done_minutes / 60 / maxHours) * 100
            const current = i === weeks.length - 1
            return (
              <button key={w.week_start} type="button" className="group relative z-[1] flex h-full flex-1 items-end justify-center focus-visible:ring-0"
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
                aria-label={`Week of ${formatDay(w.week_start)}: ${formatMinutes(w.done_minutes)} done of ${formatMinutes(w.planned_minutes)} planned`}>
                <span className={cn('relative w-full max-w-[34px] rounded-t-[4px] bg-subtle ring-1 ring-inset ring-border transition-colors', hover === i && 'ring-border-strong/50')}
                  style={{ height: `${Math.max(plannedPct, w.planned_minutes ? 2 : 0)}%` }}>
                </span>
                <span className={cn('absolute bottom-0 w-full max-w-[34px] rounded-t-[4px] bg-primary transition-[height] duration-500', !current && hover !== null && hover !== i && 'opacity-60')}
                  style={{ height: `${donePct}%` }} />
                {hover === i && (
                  <span className="pointer-events-none absolute bottom-full z-10 mb-2 w-max max-w-[180px] rounded-md border border-border bg-surface px-2.5 py-1.5 text-left text-xs shadow-pop">
                    <span className="block font-medium">Week of {formatDay(w.week_start)}</span>
                    <span className="tabular block text-fg-muted">{formatMinutes(w.done_minutes)} done</span>
                    <span className="tabular block text-fg-muted">{formatMinutes(w.planned_minutes)} planned</span>
                  </span>
                )}
              </button>
            )
          })}
        </div>
        <div className="mt-1.5 flex gap-2 pl-8 sm:gap-3">
          {weeks.map((w, i) => (
            <span key={w.week_start} className={cn('tabular flex-1 text-center text-[10px] text-fg-subtle', i === weeks.length - 1 && 'font-medium text-fg-muted')}>
              {i === weeks.length - 1 ? 'This wk' : formatDay(w.week_start)}
            </span>
          ))}
        </div>
      </div>
    </Card>
  )
}

const TRACK_LABEL: Record<string, string> = { mixed: 'Mixed round', resume: 'Resume deep-dive', jd: 'Job description', fundamentals: 'CS fundamentals', behavioral: 'HR / behavioral' }

/** Mock-interview scores over time, oldest to newest, on a fixed 0-100 scale. */
export function InterviewTrendChart({ points }: { points: InterviewPoint[] }) {
  if (!points.length) {
    return (
      <Card>
        <CardHeader title="Mock interview scores" />
        <div className="px-5 py-6 text-sm text-fg-muted">
          Your scores appear here after your first mock interview. <Link href="/dashboard/interview" className="font-medium text-primary hover:underline">Start one</Link>
        </div>
      </Card>
    )
  }
  const first = points[0].score
  const last = points[points.length - 1].score
  return (
    <Card data-testid="interview-chart">
      <CardHeader title="Mock interview scores" description={points.length > 1 ? `${first} → ${last} over your last ${points.length}` : 'Your first one: take another to see a trend.'} />
      <ScoreLine points={points.map((p) => ({ id: p.id, score: p.score, at: p.at, label: TRACK_LABEL[p.track] ?? p.track }))} />
    </Card>
  )
}

export interface ScorePoint { id: string; score: number; at: string; label: string }

/** A 0-100 score over time: one line, a dot per reading with a hover tooltip, the latest value labelled. */
export function ScoreLine({ points, height = 'h-36' }: { points: ScorePoint[]; height?: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const n = points.length
  const x = (i: number) => (n === 1 ? 50 : 4 + (i / (n - 1)) * 92)
  const y = (s: number) => 100 - s
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(p.score)}`).join(' ')
  return (
    <div className="px-5 pb-4 pt-4">
      <div className={cn('relative pl-7', height)}>
        {[0, 50, 100].map((g) => (
          <div key={g} className="pointer-events-none absolute inset-x-0 flex items-center" style={{ top: `${y(g)}%`, transform: 'translateY(-50%)' }}>
            <span className="tabular w-6 pr-1 text-right text-[10px] text-fg-subtle">{g}</span>
            <span className="h-px flex-1 bg-border" />
          </div>
        ))}
        <div className="absolute inset-y-0 left-7 right-0">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible" aria-hidden>
            <path d={path} fill="none" stroke="rgb(var(--primary))" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
            {hover !== null && <line x1={x(hover)} x2={x(hover)} y1="0" y2="100" stroke="rgb(var(--border-strong))" strokeWidth="1" vectorEffect="non-scaling-stroke" opacity="0.5" />}
          </svg>
          {points.map((p, i) => (
            <button key={p.id} type="button" className="absolute -ml-3 -mt-3 grid h-6 w-6 place-items-center focus-visible:ring-0"
              style={{ left: `${x(i)}%`, top: `${y(p.score)}%` }}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
              aria-label={`${p.label}, ${formatDay(p.at)}: ${p.score} out of 100`}>
              <span className={cn('h-2.5 w-2.5 rounded-full border-2 border-surface bg-primary ring-1 ring-primary transition-transform', hover === i && 'scale-125')} />
              {i === n - 1 && hover === null && <span className="tabular absolute -top-4 text-[11px] font-semibold text-fg">{p.score}</span>}
              {hover === i && (
                <span className={cn('pointer-events-none absolute bottom-full z-10 mb-1 w-max max-w-[220px] rounded-md border border-border bg-surface px-2.5 py-1.5 text-left text-xs shadow-pop',
                  x(i) > 70 ? 'right-0' : x(i) < 30 ? 'left-0' : '')}>
                  <span className="tabular block font-medium">{p.score} / 100</span>
                  <span className="block truncate text-fg-muted">{p.label}</span>
                  <span className="block text-fg-subtle">{formatDay(p.at)}</span>
                </span>
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

