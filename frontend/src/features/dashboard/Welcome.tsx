'use client'

import { Check, Clock, MessageSquare } from 'lucide-react'

import { Button, ButtonLink, Card } from '@/components/ui'
import { useCoach } from '@/features/coach/CoachPanel'
import type { DashboardOverview } from '@/lib/api/types'
import { cn } from '@/lib/utils'

/*
 * The first screen a new student sees. One illustration carries the page (the road from a study plan to an offer
 * letter, with your progress drawn on it); the step cards show a small preview of what each feature gives you.
 * Everything is drawn with theme colours, so light and dark mode both work without separate artwork.
 */

type Step = DashboardOverview['setup'][number]

const C = {
  surface: 'rgb(var(--surface))',
  subtle: 'rgb(var(--subtle))',
  border: 'rgb(var(--border))',
  strong: 'rgb(var(--border-strong))',
  primary: 'rgb(var(--primary))',
  soft: 'rgb(var(--primary-soft))',
  muted: 'rgb(var(--fg-muted))',
  faint: 'rgb(var(--fg-subtle))',
  warning: 'rgb(var(--warning))',
}

const STEP_COPY: Record<string, { title: string; body: string; minutes: string; cta: string; short: string }> = {
  plan: {
    title: 'Create your study plan', short: 'Plan', minutes: '5 min', cta: 'Create my plan',
    body: 'Answer five questions about your goal and your time. You get a day-by-day plan up to your target date.',
  },
  resume: {
    title: 'Upload your resume', short: 'Resume', minutes: '1 min', cta: 'Upload resume',
    body: 'PDF or DOCX. See exactly what a company’s screening software reads from it.',
  },
  review: {
    title: 'Get a resume review', short: 'Review', minutes: '2 min', cta: 'Review my resume',
    body: 'A score out of 100, what is holding it back, and a rewrite for every weak bullet.',
  },
  interview: {
    title: 'Take a mock interview', short: 'Interview', minutes: '10 min', cta: 'Start a mock interview',
    body: 'Spoken or typed, with follow-up questions. The report shows which topics need work.',
  },
}

// ---------- The road: plan -> resume -> review -> interview -> offer ----------

const STOPS = [
  { x: 62, y: 150 }, { x: 138, y: 122 }, { x: 212, y: 96 }, { x: 278, y: 66 },
]
const START = { x: 10, y: 170 }
const OFFER = { x: 342, y: 40 }

function seg(a: { x: number; y: number }, b: { x: number; y: number }) {
  const mx = (a.x + b.x) / 2
  return `C${mx},${a.y} ${mx},${b.y} ${b.x},${b.y}`
}

function RoadIllustration({ steps }: { steps: Step[] }) {
  const points = [START, ...STOPS, OFFER]
  const doneCount = steps.findIndex((s) => !s.done) === -1 ? steps.length : steps.findIndex((s) => !s.done)
  const travelled = `M${START.x},${START.y} ` + points.slice(1, doneCount + 1).map((p, i) => seg(points[i], p)).join(' ')
  const ahead = `M${points[doneCount].x},${points[doneCount].y} ` + points.slice(doneCount + 1).map((p, i) => seg(points[doneCount + i], p)).join(' ')
  return (
    <svg viewBox="0 0 380 200" className="h-auto w-full" role="img"
      aria-label={`Your road to placement: ${doneCount} of ${steps.length} setup steps done.`}>
      {/* ground: soft contour lines */}
      <path d="M0,188 C90,176 170,192 380,170" fill="none" stroke={C.border} strokeWidth="1" />
      <path d="M0,200 C120,186 220,200 380,184" fill="none" stroke={C.border} strokeWidth="1" opacity="0.6" />

      {/* road bed, then the part ahead (dashed) and the part travelled (solid) */}
      <path d={`M${START.x},${START.y} ` + points.slice(1).map((p, i) => seg(points[i], p)).join(' ')}
        fill="none" stroke={C.subtle} strokeWidth="14" strokeLinecap="round" />
      {doneCount < points.length - 1 && (
        <path d={ahead} fill="none" stroke={C.strong} strokeWidth="2" strokeDasharray="2 7" strokeLinecap="round" />
      )}
      {doneCount > 0 && <path d={travelled} fill="none" stroke={C.primary} strokeWidth="3" strokeLinecap="round" />}

      {/* stops */}
      {STOPS.map((p, i) => {
        const done = steps[i]?.done
        const current = i === doneCount
        const label = STEP_COPY[steps[i]?.key]?.short ?? ''
        return (
          <g key={i}>
            {current && (
              <circle cx={p.x} cy={p.y} r="16" fill={C.primary} opacity="0.18" className="motion-safe:animate-pulse" />
            )}
            <circle cx={p.x} cy={p.y} r="11" fill={done ? C.primary : C.surface} stroke={done || current ? C.primary : C.strong} strokeWidth="2" />
            {done
              ? <path d={`M${p.x - 4.5},${p.y} l3,3 l6,-6`} fill="none" stroke={C.surface} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              : <text x={p.x} y={p.y + 4} textAnchor="middle" fontSize="11" fontWeight="600" fill={current ? C.primary : C.muted}>{i + 1}</text>}
            <text x={p.x} y={p.y + 32} textAnchor="middle" fontSize="12" fontWeight={current ? 600 : 500}
              fill={current ? C.primary : C.muted}>{label}</text>
          </g>
        )
      })}

      {/* the offer letter at the end of the road */}
      <g transform={`translate(${OFFER.x - 24} ${OFFER.y - 30}) rotate(-6 24 18)`}>
        <rect x="0" y="0" width="50" height="36" rx="4" fill={C.surface} stroke={C.strong} strokeWidth="1.5" />
        <path d="M2,3 L25,20 L48,3" fill="none" stroke={C.strong} strokeWidth="1.5" strokeLinejoin="round" />
        <circle cx="25" cy="22" r="7" fill={C.warning} />
        <path d="M22,22 l2,2 l4,-4" fill="none" stroke={C.surface} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <text x={OFFER.x + 2} y={OFFER.y + 30} textAnchor="middle" fontSize="12" fontWeight="600" fill={C.muted}>Offer</text>

      {/* a few sparkles near the goal */}
      {[[370, 16, 1], [312, 18, 0.7], [374, 70, 0.6]].map(([x, y, s], i) => (
        <path key={i} transform={`translate(${x} ${y}) scale(${s})`} d="M0,-6 L1.5,-1.5 L6,0 L1.5,1.5 L0,6 L-1.5,1.5 L-6,0 L-1.5,-1.5 Z" fill={C.primary} opacity="0.55" />
      ))}
    </svg>
  )
}

// ---------- Small previews of each feature ----------

function PlanArt() {
  const filled = new Set([0, 1, 2, 7, 8, 14])
  return (
    <svg viewBox="0 0 160 84" className="h-full w-full" aria-hidden>
      {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, i) => (
        <text key={i} x={18 + i * 21} y="14" textAnchor="middle" fontSize="8" fill={C.faint}>{d}</text>
      ))}
      {Array.from({ length: 21 }, (_, n) => {
        const col = n % 7
        const row = Math.floor(n / 7)
        const today = n === 3
        return (
          <g key={n}>
            <rect x={9 + col * 21} y={22 + row * 20} width="18" height="15" rx="3"
              fill={filled.has(n) ? C.primary : C.surface} stroke={today ? C.primary : C.border} strokeWidth={today ? 1.5 : 1}
              opacity={filled.has(n) ? 0.9 - row * 0.2 : 1} />
            {filled.has(n) && row === 0 && <path d={`M${13 + col * 21},${29 + row * 20} l3,3 l5,-5`} fill="none" stroke={C.surface} strokeWidth="1.5" strokeLinecap="round" />}
          </g>
        )
      })}
    </svg>
  )
}

function Paper({ children }: { children?: React.ReactNode }) {
  return (
    <g>
      <rect x="44" y="6" width="72" height="78" rx="4" fill={C.surface} stroke={C.border} />
      <rect x="54" y="15" width="30" height="5" rx="2" fill={C.strong} />
      <rect x="54" y="24" width="44" height="3" rx="1.5" fill={C.border} />
      {[36, 44, 52, 60, 68].map((y, i) => <rect key={y} x="54" y={y} width={i % 2 ? 40 : 52} height="3" rx="1.5" fill={C.border} />)}
      {children}
    </g>
  )
}

function ResumeArt() {
  return (
    <svg viewBox="0 0 160 84" className="h-full w-full" aria-hidden>
      <Paper />
      <circle cx="116" cy="62" r="13" fill={C.primary} />
      <path d="M116,68 V56 M111,61 l5,-5 l5,5" fill="none" stroke={C.surface} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function ReviewArt() {
  const r = 12
  const c = 2 * Math.PI * r
  return (
    <svg viewBox="0 0 160 84" className="h-full w-full" aria-hidden>
      <Paper>
        <rect x="52" y="49" width="56" height="9" rx="2" fill={C.warning} opacity="0.22" />
      </Paper>
      <g transform="translate(118 22)">
        <circle r="17" fill={C.surface} stroke={C.border} />
        <circle r={r} fill="none" stroke={C.subtle} strokeWidth="3.5" />
        <circle r={r} fill="none" stroke={C.primary} strokeWidth="3.5" strokeLinecap="round" strokeDasharray={`${c * 0.78} ${c}`} transform="rotate(-90)" />
        <text y="3.5" textAnchor="middle" fontSize="10" fontWeight="700" fill={C.muted}>78</text>
      </g>
      <path d="M30,53 h14" stroke={C.warning} strokeWidth="1.5" strokeDasharray="2 2" />
      <circle cx="28" cy="53" r="3" fill={C.warning} />
    </svg>
  )
}

function InterviewArt() {
  return (
    <svg viewBox="0 0 160 84" className="h-full w-full" aria-hidden>
      <rect x="14" y="10" width="86" height="22" rx="8" fill={C.surface} stroke={C.border} />
      <rect x="22" y="17" width="54" height="3" rx="1.5" fill={C.strong} />
      <rect x="22" y="23" width="38" height="3" rx="1.5" fill={C.border} />
      <rect x="60" y="40" width="86" height="22" rx="8" fill={C.primary} opacity="0.9" />
      {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((i) => {
        const h = [4, 8, 12, 7, 14, 9, 5, 11, 6, 9, 4][i]
        return <rect key={i} x={70 + i * 6.5} y={51 - h / 2} width="3" height={h} rx="1.5" fill={C.surface} />
      })}
      <circle cx="30" cy="62" r="13" fill={C.soft} stroke={C.primary} strokeWidth="1.5" />
      <rect x="26.5" y="54" width="7" height="11" rx="3.5" fill={C.primary} />
      <path d="M23,61 a7,7 0 0 0 14,0 M30,68 v4" fill="none" stroke={C.primary} strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

const ART: Record<string, () => JSX.Element> = { plan: PlanArt, resume: ResumeArt, review: ReviewArt, interview: InterviewArt }

// ---------- Pieces used by the dashboard ----------

/** The setup steps as cards: the next one is highlighted, finished ones are ticked. */
export function SetupSteps({ steps, compact = false }: { steps: Step[]; compact?: boolean }) {
  const next = steps.find((s) => !s.done)?.key
  const resumeDone = steps.find((s) => s.key === 'resume')?.done ?? true
  return (
    <ol data-testid="setup-checklist" className={cn('grid gap-4', compact ? 'sm:grid-cols-2 xl:grid-cols-4' : 'sm:grid-cols-2 xl:grid-cols-4')}>
      {steps.map((step, i) => {
        const copy = STEP_COPY[step.key] ?? { title: step.label, body: '', minutes: '', cta: 'Open', short: '' }
        const Art = ART[step.key]
        const isNext = step.key === next
        const blocked = step.key === 'review' && !resumeDone
        return (
          <li key={step.key} className={cn('flex flex-col overflow-hidden rounded-lg border bg-surface',
            isNext ? 'border-primary shadow-[0_0_0_3px_rgb(var(--primary)/0.12)]' : 'border-border')}>
            {!compact && Art && (
              <div className={cn('relative hidden h-28 border-b border-border bg-subtle/60 px-4 py-3 sm:block', step.done && 'opacity-50 grayscale')}>
                <Art />
              </div>
            )}
            <div className="flex flex-1 flex-col p-4">
              <div className="flex items-center justify-between gap-2">
                <span className={cn('grid h-6 w-6 place-items-center rounded-full text-xs font-semibold',
                  step.done ? 'bg-primary text-primary-fg' : isNext ? 'bg-primary-soft text-primary-soft-fg ring-1 ring-primary/40' : 'bg-subtle text-fg-muted')}>
                  {step.done ? <Check className="h-3.5 w-3.5" aria-label="Done" /> : i + 1}
                </span>
                {copy.minutes && !step.done && (
                  <span className="flex items-center gap-1 text-xs text-fg-subtle"><Clock className="h-3 w-3" aria-hidden /> {copy.minutes}</span>
                )}
                {step.done && <span className="text-xs font-medium text-success">Done</span>}
              </div>
              <h3 className={cn('mt-3 text-md', step.done && 'text-fg-muted')}>{step.label}</h3>
              {!compact && <p className="mt-1 flex-1 text-sm text-fg-muted">{copy.body}</p>}
              {!step.done && (
                <div className={cn(compact ? 'mt-3' : 'mt-4')}>
                  {blocked
                    ? <p className="text-xs text-fg-subtle">Unlocks after you upload a resume.</p>
                    : <ButtonLink href={step.href} size="sm" variant={isNext ? 'primary' : 'secondary'}>{copy.cta}</ButtonLink>}
                </div>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

const STARTERS = [
  'Placements start in 3 months. What should I focus on first?',
  'What do recruiters check first on a fresher’s resume?',
  'Which topics come up most in campus technical interviews?',
]

/** The whole Today page for someone who hasn't set anything up yet. */
export function WelcomeScreen({ steps, name }: { steps: Step[]; name?: string | null }) {
  const { ask, setOpen } = useCoach()
  const next = steps.find((s) => !s.done) ?? steps[0]
  const first = name?.split(' ')[0]
  return (
    <div className="space-y-6" data-testid="welcome">
      <Card className="overflow-hidden">
        <div className="grid items-center gap-6 p-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] md:p-8">
          <div className="max-w-md">
            <h2 className="text-3xl leading-tight tracking-tight">
              {first ? `${first}, here’s your road to placement` : 'Here’s your road to placement'}
            </h2>
            <p className="mt-3 text-md text-fg-muted">
              Four steps, about 20 minutes in all. Each one feeds the next: your plan picks up the gaps your resume
              review and mock interviews find.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <ButtonLink href={next.href}>{STEP_COPY[next.key]?.cta ?? 'Start'}</ButtonLink>
              <Button variant="secondary" onClick={() => setOpen(true)}>
                <MessageSquare className="h-4 w-4" /> Ask the coach
              </Button>
            </div>
          </div>
          <div className="rounded-lg bg-[radial-gradient(rgb(var(--border))_1px,transparent_1px)] [background-size:16px_16px] p-2 md:p-4">
            <RoadIllustration steps={steps} />
          </div>
        </div>
      </Card>

      <SetupSteps steps={steps} />

      <Card className="flex flex-col gap-4 p-5 md:flex-row md:items-center">
        <div className="flex items-center gap-3 md:w-64 md:shrink-0">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-primary-soft text-primary-soft-fg">
            <MessageSquare className="h-5 w-5" aria-hidden />
          </span>
          <div>
            <p className="font-medium">Not sure where to begin?</p>
            <p className="text-sm text-fg-muted">The coach answers in seconds.</p>
          </div>
        </div>
        <ul className="flex flex-wrap gap-2">
          {STARTERS.map((q) => (
            <li key={q}>
              <button type="button" data-testid="welcome-ask" data-question={q} onClick={() => ask(q)}
                className="rounded-full border border-border bg-surface px-3 py-1.5 text-left text-sm text-fg hover:border-primary hover:text-primary">
                {q}
              </button>
            </li>
          ))}
        </ul>
      </Card>

      <p className="text-center text-xs text-fg-subtle">
        Your readiness score, study charts and interview trends appear here once you finish a step.
      </p>
    </div>
  )
}
