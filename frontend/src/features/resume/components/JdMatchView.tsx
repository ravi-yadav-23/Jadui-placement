'use client'

import Link from 'next/link'
import { useState } from 'react'
import { AlertOctagon, ArrowRight, Check, CheckCircle2, CircleDashed, ListOrdered, MinusCircle, Undo2, XCircle } from 'lucide-react'

import type { JdMatch, KnockoutResult, RequirementMatch } from '@/lib/api/types'
import { cn } from '@/lib/utils'
import { useMarks } from '../hooks'
import { FillableRewrite } from './GeneralReviewView'
import ScoreCard, { type Verdict } from './ScoreCard'

type Status = RequirementMatch['status']
const STATUS: Record<Status, { icon: React.ReactNode; label: string; next: string }> = {
  missing: { icon: <XCircle className="h-4 w-4 text-danger" aria-hidden />, label: 'Missing',
    next: "Don't claim it. Learn it and build something with it, then add a bullet." },
  listed_only: { icon: <MinusCircle className="h-4 w-4 text-warning" aria-hidden />, label: 'Listed, not shown',
    next: 'Only in your skills list. Add a bullet that shows where you used it.' },
  partial: { icon: <CircleDashed className="h-4 w-4 text-warning" aria-hidden />, label: 'Partial',
    next: 'Make the bullet show depth: what you built with it and the result.' },
  strong: { icon: <CheckCircle2 className="h-4 w-4 text-success" aria-hidden />, label: 'Proven', next: '' },
}
// The backend message often starts with the tier name, which the card already shows.
function tierNote(message: string, label: string) {
  const rest = message.replace(new RegExp(`^\\s*${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[.!:,-]*\\s*`, 'i'), '')
  return rest ? rest.charAt(0).toUpperCase() + rest.slice(1) : message
}

const ORDER: Status[] = ['missing', 'listed_only', 'partial', 'strong']

const TIER: Record<JdMatch['tier'], Omit<Verdict, 'note'>> = {
  strong: { label: 'Strong fit', tone: 'success' },
  good: { label: 'Good fit', tone: 'success' },
  stretch: { label: 'Stretch', tone: 'warning' },
  not_a_fit: { label: 'Not a fit yet', tone: 'danger' },
}

type Filter = 'all' | 'missing' | 'partial' | 'strong'
const FILTERS: { key: Filter; label: string; has: (s: Status) => boolean }[] = [
  { key: 'all', label: 'All', has: () => true },
  { key: 'missing', label: 'Missing', has: (s) => s === 'missing' },
  { key: 'partial', label: 'Partial or only listed', has: (s) => s === 'partial' || s === 'listed_only' },
  { key: 'strong', label: 'Proven', has: (s) => s === 'strong' },
]

const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

function KnockoutBanner({ knockouts }: { knockouts: KnockoutResult[] }) {
  const notOk = knockouts.filter((k) => k.status !== 'ok')
  if (notOk.length === 0) return null
  const conflict = notOk.some((k) => k.status === 'conflict')
  return (
    <section id="knockouts" data-testid="knockouts" className={cn('scroll-mt-6 rounded-lg border p-4',
      conflict ? 'border-danger/40 bg-danger/5' : 'border-warning/40 bg-warning/5')}>
      <p className={cn('flex items-center gap-2 font-semibold', conflict ? 'text-danger' : 'text-warning')}>
        <AlertOctagon className="h-4 w-4" aria-hidden /> {conflict ? 'You may not be eligible' : 'Eligibility to confirm'}
      </p>
      <p className="mt-0.5 text-sm text-fg-muted">Companies often filter on these before anyone reads the resume.</p>
      <ul className="mt-2.5 space-y-1.5 text-sm text-fg">
        {notOk.map((k) => (
          <li key={k.type + k.jd_value} className="flex gap-2">
            <span className={cn('mt-2 h-1.5 w-1.5 shrink-0 rounded-full', k.status === 'conflict' ? 'bg-danger' : 'bg-warning')} aria-hidden />
            <span><span className="font-medium">{k.jd_value}.</span> {k.message}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function inPlan(r: RequirementMatch, gaps: string[]) {
  const text = r.text.toLowerCase()
  return gaps.some((g) => text.includes(g.toLowerCase()) || (r.skills ?? []).some((s) => s.toLowerCase() === g.toLowerCase()))
}

function RequirementRow({ match, planned }: { match: RequirementMatch; planned: boolean }) {
  const status = STATUS[match.status]
  return (
    <li className="flex gap-3 px-1 py-3" data-testid="requirement">
      <span className="mt-0.5 shrink-0">{status.icon}</span>
      <div className="min-w-0 flex-1">
        <p className="text-sm leading-relaxed text-fg">{match.text}</p>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span className={cn('font-medium', match.status === 'strong' ? 'text-success' : match.status === 'missing' ? 'text-danger' : 'text-warning')}>{status.label}</span>
          <span className="rounded border border-border px-1.5 py-px text-fg-muted">{match.kind === 'must' ? 'Must-have' : 'Nice to have'}</span>
          {planned && <span className="rounded bg-primary/10 px-1.5 py-px text-primary">In your study plan</span>}
        </p>
        <p className="mt-1 text-sm text-fg-muted">{match.reason}</p>
        {status.next && <p className="mt-1 text-sm text-fg-muted"><span className="font-medium text-fg">Next: </span>{status.next}</p>}
        {match.evidence?.map((ev) => (
          <blockquote key={ev.bullet_id} className="mt-2 border-l-2 border-success/50 pl-3 text-sm text-fg-muted">
            &ldquo;{ev.text}&rdquo;
          </blockquote>
        ))}
      </div>
    </li>
  )
}

/** One bar split by status, with the counts beside each colour. */
function CoverageBar({ reqs }: { reqs: RequirementMatch[] }) {
  const parts = [
    { label: 'Proven', n: reqs.filter((r) => r.status === 'strong').length, bar: 'bg-success' },
    { label: 'Partial or only listed', n: reqs.filter((r) => r.status === 'partial' || r.status === 'listed_only').length, bar: 'bg-warning' },
    { label: 'Missing', n: reqs.filter((r) => r.status === 'missing').length, bar: 'bg-danger' },
  ]
  return (
    <div data-testid="coverage">
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-subtle" role="img" aria-label={parts.map((p) => `${p.label}: ${p.n}`).join(', ')}>
        {parts.map((p) => p.n > 0 && <div key={p.label} className={cn('h-full', p.bar)} style={{ width: `${(p.n / reqs.length) * 100}%` }} />)}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-1.5">
            <span className={cn('h-2 w-2 rounded-full', p.bar)} aria-hidden /> {p.label} <span className="tabular font-medium text-fg">{p.n}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Chips({ items, tone }: { items: string[]; tone: 'warning' | 'neutral' }) {
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {items.map((k) => (
        <span key={k} className={cn('rounded-full border px-2.5 py-0.5 text-sm',
          tone === 'warning' ? 'border-warning/40 bg-warning/5 text-fg' : 'border-border text-fg-muted')}>{k}</span>
      ))}
    </div>
  )
}

export default function JdMatchView({ match, analysisId, marked }: { match: JdMatch; analysisId: string; marked?: string[] | null }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [mustOnly, setMustOnly] = useState(false)
  const { fixed: applied, toggle, error: markError, synced } = useMarks(analysisId, marked, `jadui-review-fixed:jd:${analysisId}`)
  const reqs = match.requirements
  const gaps = match.gaps ?? []
  const musts = reqs.filter((r) => r.kind === 'must')
  const mustsProven = musts.filter((r) => r.status === 'strong').length
  const knockouts = (match.knockouts ?? []).filter((k) => k.status !== 'ok')
  const surface = match.keywords_to_surface ?? []
  const missingKw = match.missing_keywords ?? []
  const tailored = match.tailored_bullets ?? []

  const shown = reqs
    .filter((r) => FILTERS.find((f) => f.key === filter)!.has(r.status) && (!mustOnly || r.kind === 'must'))
    .sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || (a.kind === b.kind ? 0 : a.kind === 'must' ? -1 : 1))

  // Bullet texts we know (evidence quotes and tailored originals), to show which bullets to lead with.
  const texts = new Map<string, string>()
  for (const r of reqs) for (const ev of r.evidence ?? []) texts.set(ev.bullet_id, ev.text)
  for (const t of tailored) texts.set(t.bullet_id, t.original)
  const lead = (match.bullet_order ?? []).filter((id) => texts.has(id)).slice(0, 3)

  const missingMusts = musts.filter((r) => r.status === 'missing')
  const listed = reqs.filter((r) => r.status === 'listed_only')
  // Keywords not already covered by the "show skills you only list" step.
  const listedText = listed.map((r) => [r.text, ...(r.skills ?? [])].join(' ').toLowerCase()).join(' | ')
  const extraKw = surface.filter((k) => !listedText.includes(k.toLowerCase()))
  const showReqs = (f: Filter) => { setFilter(f); setMustOnly(false); scrollTo('requirements') }
  const actions = [
    knockouts.length > 0 && { text: `Confirm you meet ${knockouts.length === 1 ? 'the eligibility rule' : `${knockouts.length} eligibility rules`}: ${knockouts.map((k) => k.jd_value).join(', ')}.`, go: () => scrollTo('knockouts') },
    missingMusts.length > 0 && { text: `${missingMusts.length} must-${missingMusts.length === 1 ? 'have is' : 'haves are'} missing. Don't claim ${missingMusts.length === 1 ? 'it' : 'them'}; ${gaps.length ? (missingMusts.length === 1 ? "it's in your study plan" : "they're in your study plan") : 'learn them first'}.`, go: () => showReqs('missing') },
    listed.length > 0 && { text: `Show ${listed.length === 1 ? 'a skill' : `${listed.length} skills`} you only list in a real bullet: ${listed.slice(0, 3).flatMap((r) => r.skills?.length ? r.skills.slice(0, 1) : [r.text]).join(', ')}.`, go: () => showReqs('partial') },
    extraKw.length > 0 && { text: `Work ${extraKw.length === 1 ? 'a keyword' : `${extraKw.length} keywords`} into bullets where true: ${extraKw.slice(0, 4).join(', ')}${extraKw.length > 4 ? '…' : ''}.`, go: () => scrollTo('keywords') },
    tailored.length > 0 && { text: `Use the ${tailored.length === 1 ? 'tailored bullet' : `${tailored.length} tailored bullets`} below in the copy you send.`, go: () => scrollTo('tailoring') },
  ].filter(Boolean) as { text: string; go: () => void }[]

  return (
    <div className="space-y-6">
      <KnockoutBanner knockouts={match.knockouts ?? []} />

      <ScoreCard title={`Match: ${match.jd_title}${match.jd_company ? `, ${match.jd_company}` : ''}`}
        score={match.overall_score} subScores={match.sub_scores}
        verdict={{ ...TIER[match.tier], note: tierNote(match.tier_message, TIER[match.tier].label) }}
        footnote="Every Proven requirement quotes the bullet that proves it. Being listed in your skills section alone counts as half.">
        {musts.length > 0 && (
          <p className="text-xs text-fg-muted"><span className="tabular font-medium text-fg">{mustsProven}</span> of {musts.length} must-haves proven</p>
        )}
      </ScoreCard>

      {(actions.length > 0 || lead.length > 0) && (
        <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
          {actions.length > 0 && (
            <section className="card-base">
              <h2 className="text-lg font-semibold text-fg">What to do next</h2>
              <ol className="mt-3 space-y-2">
                {actions.map((a, i) => (
                  <li key={a.text}>
                    <button type="button" onClick={a.go} className="group flex w-full gap-3 rounded-md p-1 text-left text-sm leading-relaxed text-fg hover:bg-subtle">
                      <span className="tabular flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{i + 1}</span>
                      <span className="min-w-0 flex-1 pt-0.5">{a.text}</span>
                      <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-fg-subtle opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
                    </button>
                  </li>
                ))}
              </ol>
            </section>
          )}
          {lead.length > 0 && (
            <section className="card-base">
              <h2 className="flex items-center gap-2 text-lg font-semibold text-fg"><ListOrdered className="h-4 w-4 text-primary" aria-hidden /> Lead with these</h2>
              <p className="mt-0.5 text-sm text-fg-muted">Your bullets that fit this job best. Put them first in their section.</p>
              <ol className="mt-3 space-y-2.5">
                {lead.map((id, i) => (
                  <li key={id} className="flex gap-2.5 text-sm leading-relaxed text-fg">
                    <span className="tabular shrink-0 font-semibold text-primary">{i + 1}.</span> {texts.get(id)}
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}

      {reqs.length > 0 && (
        <section id="requirements" className="card-base scroll-mt-6 space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-lg font-semibold text-fg">Requirements</h2>
            <p className="tabular text-sm text-fg-muted">
              {reqs.filter((r) => r.status === 'strong').length} of {reqs.length} proven
            </p>
          </div>
          <CoverageBar reqs={reqs} />
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter requirements">
            {FILTERS.map((f) => {
              const n = reqs.filter((r) => f.has(r.status) && (!mustOnly || r.kind === 'must')).length
              return (
                <button key={f.key} type="button" onClick={() => setFilter(f.key)} aria-pressed={filter === f.key}
                  className={cn('rounded-full border px-3 py-1 text-xs transition-colors',
                    filter === f.key ? 'border-primary bg-primary/10 text-primary' : 'border-border text-fg-muted hover:border-border-strong hover:text-fg')}>
                  {f.label} <span className="tabular ml-0.5 opacity-70">{n}</span>
                </button>
              )
            })}
            {musts.length > 0 && musts.length < reqs.length && (
              <label className="ml-auto flex cursor-pointer items-center gap-1.5 text-xs text-fg-muted">
                <input type="checkbox" checked={mustOnly} onChange={(e) => setMustOnly(e.target.checked)} className="h-3.5 w-3.5 accent-[rgb(var(--primary))]" />
                Must-haves only
              </label>
            )}
          </div>
          {shown.length > 0
            ? <ul className="divide-y divide-border">{shown.map((r) => <RequirementRow key={r.requirement_id} match={r} planned={r.status !== 'strong' && inPlan(r, gaps)} />)}</ul>
            : <p className="text-sm text-fg-muted">Nothing here with this filter.</p>}
        </section>
      )}

      {(surface.length > 0 || missingKw.length > 0) && (
        <section id="keywords" className="card-base scroll-mt-6 space-y-4">
          <h2 className="text-lg font-semibold text-fg">Keywords recruiters search for</h2>
          {surface.length > 0 && (
            <div>
              <p className="text-sm text-fg">You have these, but no bullet shows them. Add them where they&apos;re true.</p>
              <Chips items={surface} tone="warning" />
            </div>
          )}
          {missingKw.length > 0 && (
            <div>
              <p className="text-sm text-fg">Not on your resume. Only add one once you&apos;ve really used it.</p>
              <Chips items={missingKw} tone="neutral" />
            </div>
          )}
        </section>
      )}

      {(tailored.length > 0 || match.summary_suggestion) && (
        <section id="tailoring" className="card-base scroll-mt-6 space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold text-fg">Tailored for this job</h2>
              <p className="mt-0.5 text-sm text-fg-muted">Same facts, reworded towards the job. Blanks are for your real numbers.</p>
            </div>
            {tailored.length > 0 && (
              <p className="text-sm text-fg-muted" data-testid="applied-progress"
                title={synced ? 'Saved to your account, so it shows on every device' : 'Saved in this browser'}>
                <span className="tabular font-semibold text-fg">{tailored.filter((t) => applied.includes(t.bullet_id)).length}</span> of {tailored.length} applied
              </p>
            )}
          </div>
          {markError && <p role="status" className="text-sm text-warning" data-testid="mark-error">{markError}</p>}
          {match.summary_suggestion && <FillableRewrite text={match.summary_suggestion} label="Summary line for this job" />}
          <ul className="space-y-3">
            {tailored.map((t) => applied.includes(t.bullet_id) ? (
              <li key={t.bullet_id} className="flex items-center gap-3 rounded-lg border border-border px-4 py-2.5 text-sm">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-success" aria-hidden />
                <span className="min-w-0 flex-1 truncate text-fg-muted">{t.original}</span>
                <button type="button" onClick={() => toggle(t.bullet_id)} className="inline-flex shrink-0 items-center gap-1 text-xs text-fg-muted hover:text-fg">
                  <Undo2 className="h-3 w-3" aria-hidden /> Undo
                </button>
              </li>
            ) : (
              <li key={t.bullet_id} className="rounded-lg border border-border bg-surface p-4" data-testid="tailored-bullet">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-xs font-medium text-fg-subtle">Your bullet now</p>
                  <button type="button" onClick={() => toggle(t.bullet_id)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-border px-2 py-0.5 text-xs text-fg-muted hover:border-success/50 hover:text-success">
                    <Check className="h-3 w-3" aria-hidden /> Mark applied
                  </button>
                </div>
                <p className="mt-1 text-sm leading-relaxed text-fg-muted">{t.original}</p>
                <div className="mt-3"><FillableRewrite text={t.rewrite} label="For this job" /></div>
                {!!t.keywords?.length && (
                  <p className="mt-2 text-xs text-fg-muted">Brings in: <span className="text-fg">{t.keywords.join(', ')}</span></p>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {gaps.length > 0 && (
        <section className="card-base">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-fg">Added to your study plan</h2>
              <p className="mt-0.5 text-sm text-fg-muted">The missing requirements. Learn them, build something with them, then run the match again.</p>
            </div>
            <Link href="/dashboard/planner" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
              Open planner <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Link>
          </div>
          <Chips items={gaps} tone="neutral" />
        </section>
      )}
    </div>
  )
}
