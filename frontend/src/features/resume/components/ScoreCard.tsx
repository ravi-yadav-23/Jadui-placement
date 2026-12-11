import { ChevronRight, Info } from 'lucide-react'

import type { SubScore } from '@/lib/api/types'
import { cn, scoreTone } from '@/lib/utils'
import { scoreColor } from './ui'

export type Verdict = { label: string; note: string; tone: 'success' | 'warning' | 'danger' }
const TONE = { success: 'text-success', warning: 'text-warning', danger: 'text-danger' } as const
const BAR = { success: 'bg-success', warning: 'bg-warning', danger: 'bg-danger' } as const

/** Plain-language band for a 0-100 score. 85+ is the bar resume checkers commonly call strong. */
export function verdict(score: number) {
  if (score >= 85) return { label: 'Strong', note: 'Ready to send. Polish the remaining bullets below.' }
  if (score >= 75) return { label: 'Good', note: 'A few fixes away from strong (85+).' }
  if (score >= 55) return { label: 'Fair', note: 'Fix the top items first; each one moves the score.' }
  return { label: 'Needs work', note: 'Start with the fixes below, then run the review again.' }
}

function ScoreRing({ score, tone }: { score: number; tone: keyof typeof TONE }) {
  const r = 52, c = 2 * Math.PI * r
  return (
    <div className="relative h-32 w-32 shrink-0">
      <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90" aria-hidden>
        <circle cx="60" cy="60" r={r} fill="none" strokeWidth="9" className="stroke-subtle" />
        <circle cx="60" cy="60" r={r} fill="none" strokeWidth="9" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - Math.min(score, 100) / 100)}
          className={cn('stroke-current transition-[stroke-dashoffset] duration-700', TONE[tone])} />
      </svg>
      <p className="absolute inset-0 flex flex-col items-center justify-center" data-testid="overall-score">
        <span className={cn('tabular text-4xl font-semibold leading-none', TONE[tone])}>{score}</span>
        <span className="mt-1 text-xs text-fg-subtle">out of 100</span>
      </p>
    </div>
  )
}

/** Overall score with a verdict, then each sub-score as a row that opens its explanation. */
export default function ScoreCard({ title, score, subScores, footnote, children, verdict: given }: {
  title: string
  verdict?: Verdict          // the page's own verdict (a JD match's fit tier) instead of the score band
  score: number
  subScores: SubScore[]
  footnote?: string
  children?: React.ReactNode
}) {
  const band = verdict(score)
  const v: Verdict = given ?? { ...band, tone: scoreTone(score) }
  return (
    <section className="card-base" data-testid="score-card">
      <div className="grid gap-6 md:grid-cols-[13rem_1fr]">
        <div className="flex flex-col items-center gap-3 text-center md:border-r md:border-border md:pr-6">
          <ScoreRing score={score} tone={v.tone} />
          <div data-testid={given ? 'tier' : 'verdict'}>
            <p className={cn('font-semibold', TONE[v.tone])}>{v.label}</p>
            <p className="mt-0.5 text-sm text-fg-muted">{v.note}</p>
          </div>
          {children}
        </div>
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-fg">{title}</h2>
          <ul className="mt-3 divide-y divide-border">
            {subScores.map((s) => {
              const tone = scoreTone(s.score, s.max)
              return (
                <li key={s.key}>
                  <details className="group">
                    <summary className="grid cursor-pointer list-none grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1.5 py-2.5 sm:grid-cols-[9rem_1fr_4.5rem] [&::-webkit-details-marker]:hidden">
                      <span className="flex items-center gap-1 text-sm text-fg">
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 text-fg-subtle transition-transform group-open:rotate-90" aria-hidden />
                        {s.label}
                      </span>
                      <span className={cn('tabular text-right text-sm font-medium sm:order-last', scoreColor(s.score, s.max))}>
                        {Math.round(s.score * 10) / 10}<span className="text-fg-subtle">/{s.max}</span>
                      </span>
                      <span className="col-span-2 h-1.5 overflow-hidden rounded-full bg-subtle sm:col-span-1">
                        <span className={cn('block h-full rounded-full', BAR[tone])} style={{ width: `${(100 * s.score) / s.max}%` }} />
                      </span>
                    </summary>
                    <p className="pb-3 pl-[1.125rem] text-sm text-fg-muted">{s.explanation}</p>
                  </details>
                </li>
              )
            })}
          </ul>
          {footnote && (
            <p className="mt-3 flex items-start gap-1.5 text-xs text-fg-subtle">
              <Info className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden /> {footnote}
            </p>
          )}
        </div>
      </div>
    </section>
  )
}
