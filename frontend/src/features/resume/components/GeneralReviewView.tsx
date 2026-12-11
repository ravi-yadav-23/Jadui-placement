'use client'

import { Fragment, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Check, CheckCircle2, ChevronRight, Copy, HelpCircle, ShieldCheck, Sparkles, Undo2 } from 'lucide-react'

import { cn } from '@/lib/utils'

import type { BulletFeedback, GeneralReview } from '@/lib/api/types'
import ScoreCard from './ScoreCard'

export const ISSUE_LABELS: Record<string, string> = {
  no_metric: 'No number / result',
  weak_start: 'Weak opening verb',
  pronoun: 'Uses I / my / we',
  passive: 'Passive voice',
  length: 'Too short or too long',
  buzzword: 'Buzzword',
  vague: 'Vague wording',
  low_depth: 'Little technical depth',
  unclear_outcome: 'Outcome unclear',
  jargon: 'Jargon',
}
const SECTIONS: Record<string, string> = { experience: 'Experience', projects: 'Projects', achievements: 'Achievements' }

/** Renders "[X]" placeholders highlighted, so the user sees what they must fill in. */
export function WithPlaceholders({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\[X\])/).map((part, i) =>
        part === '[X]' ? <mark key={i} className="rounded bg-warning/20 px-1 text-warning">[X]</mark> : part)}
    </>
  )
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <button type="button"
      className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium text-primary hover:bg-primary/10"
      onClick={() => navigator.clipboard.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1800) })}>
      {copied ? <Check className="h-3 w-3" aria-hidden /> : <Copy className="h-3 w-3" aria-hidden />} {copied ? 'Copied' : label}
    </button>
  )
}

/** A rewrite whose [X] blanks are inputs: type your real number and Copy gives the finished bullet. */
export function FillableRewrite({ text, label = 'Suggested rewrite' }: { text: string; label?: string }) {
  const parts = text.split('[X]')
  const [values, setValues] = useState<string[]>(() => Array(parts.length - 1).fill(''))
  const blanks = values.filter((v) => !v.trim()).length
  const filled = parts.map((p, i) => p + (i < values.length ? values[i].trim() || '[X]' : '')).join('')
  return (
    <div className="rounded-lg border border-primary/30 bg-primary/5 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1 text-xs font-medium text-primary"><Sparkles className="h-3 w-3" aria-hidden /> {label}</span>
        <CopyButton text={filled} />
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-fg">
        {parts.map((part, i) => (
          <Fragment key={i}>
            {part}
            {i < values.length && (
              <input value={values[i]} placeholder="X" aria-label={`Fill in blank ${i + 1}`} size={Math.max(2, values[i].length + 1)}
                onChange={(e) => setValues(values.map((v, j) => (j === i ? e.target.value : v)))}
                className={cn('mx-0.5 rounded border px-1 py-0 text-center text-sm font-medium focus:outline-none focus:ring-2 focus:ring-primary/40',
                  values[i].trim() ? 'border-primary/40 bg-surface text-fg' : 'border-warning/50 bg-warning/15 text-warning placeholder:text-warning')} />
            )}
          </Fragment>
        ))}
      </p>
      {blanks > 0 && (
        <p className="mt-1.5 text-xs text-fg-muted">Type your real {blanks === 1 ? 'number' : 'numbers'} into the highlighted {blanks === 1 ? 'blank' : 'blanks'}. Never guess one.</p>
      )}
    </div>
  )
}

/** Bullets you've marked fixed, kept in this browser per review. */
export function useFixed(analysisId: string) {
  const key = `jadui-review-fixed:${analysisId}`
  const [fixed, setFixed] = useState<string[]>([])
  useEffect(() => {
    try { setFixed(JSON.parse(localStorage.getItem(key) ?? '[]')) } catch { setFixed([]) }
  }, [key])
  const toggle = (id: string) => {
    const next = fixed.includes(id) ? fixed.filter((x) => x !== id) : [...fixed, id]
    setFixed(next)
    try { localStorage.setItem(key, JSON.stringify(next)) } catch { /* storage full or blocked: keep it in memory */ }
  }
  return { fixed, toggle }
}

function BulletCard({ bullet, fixed, onToggle, flash }: { bullet: BulletFeedback; fixed: boolean; onToggle?: () => void; flash: boolean }) {
  const where = [SECTIONS[bullet.section] ?? bullet.section, bullet.entry_title].filter(Boolean).join(': ')
  if (fixed) {
    return (
      <li id={`bullet-${bullet.bullet_id}`} data-testid="bullet-feedback"
        className="flex items-center gap-3 rounded-lg border border-border px-4 py-2.5 text-sm">
        <CheckCircle2 className="h-4 w-4 shrink-0 text-success" aria-hidden />
        <span className="min-w-0 flex-1 truncate text-fg-muted">{bullet.text}</span>
        <button type="button" onClick={onToggle} className="inline-flex shrink-0 items-center gap-1 text-xs text-fg-muted hover:text-fg">
          <Undo2 className="h-3 w-3" aria-hidden /> Undo
        </button>
      </li>
    )
  }
  return (
    <li id={`bullet-${bullet.bullet_id}`} data-testid="bullet-feedback"
      className={cn('scroll-mt-24 rounded-lg border bg-surface p-4 transition-shadow', flash ? 'border-primary ring-2 ring-primary/30' : 'border-border')}>
      <div className="flex items-start justify-between gap-3">
        <p className="min-w-0 text-xs font-medium text-fg-subtle">{where}</p>
        {onToggle && (
          <button type="button" onClick={onToggle}
            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-border px-2 py-0.5 text-xs text-fg-muted hover:border-success/50 hover:text-success">
            <Check className="h-3 w-3" aria-hidden /> Mark fixed
          </button>
        )}
      </div>
      <p className="mt-1.5 text-sm leading-relaxed text-fg">{bullet.text}</p>
      {!!bullet.issues?.length && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {bullet.issues.map((issue) => (
            <span key={issue} className="inline-flex items-center gap-1.5 rounded-full border border-border px-2 py-0.5 text-xs text-fg-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-warning" aria-hidden />{ISSUE_LABELS[issue] ?? issue}
            </span>
          ))}
        </div>
      )}
      {bullet.rewrite && <div className="mt-3"><FillableRewrite text={bullet.rewrite} /></div>}
      {!!bullet.coach_questions?.length && (
        <div className="mt-3">
          <p className="text-xs font-medium text-fg-muted">{bullet.rewrite?.includes('[X]') ? 'Answer these to fill the blanks' : 'Worth answering in the bullet'}</p>
          <ul className="mt-1 space-y-1">
            {bullet.coach_questions.map((q) => (
              <li key={q} className="flex items-start gap-1.5 text-sm text-fg-muted"><HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden /> {q}</li>
            ))}
          </ul>
        </div>
      )}
    </li>
  )
}

/** The AI sometimes cites bullet ids ("(e.g., exp1.b1, proj1.b0)"). They come out of the sentence and become
 * links under it that quote the bullet's first words and jump to its card. */
function WithBulletLinks({ text, bullets, onJump }: { text: string; bullets: Map<string, BulletFeedback>; onJump: (id: string) => void }) {
  const ids = Array.from(bullets.keys()).sort((a, b) => b.length - a.length).map((id) => id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!ids.length) return <>{text}</>
  const any = `(?:${ids.join('|')})`
  const cited = Array.from(new Set(text.match(new RegExp(`\\b${any}\\b`, 'g')) ?? []))
  if (!cited.length) return <>{text}</>
  const sentence = text
    .replace(new RegExp(`\\s*\\((?:e\\.g\\.,?|for example,?|such as|see)?\\s*${any}(?:\\s*(?:,|and)\\s*${any})*\\s*\\)`, 'gi'), '')
    .replace(new RegExp(`\\b${any}\\b`, 'g'), 'this bullet')
    .replace(/\s+([.,;:])/g, '$1')
  return (
    <>
      {sentence}
      <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
        See:
        {cited.map((id) => {
          const words = bullets.get(id)!.text.split(/\s+/)
          return (
            <button key={id} type="button" onClick={() => onJump(id)}
              className="rounded bg-primary/10 px-1.5 py-0.5 text-left text-primary hover:bg-primary/20">
              &ldquo;{words.slice(0, 5).join(' ')}{words.length > 5 ? '…' : ''}&rdquo;
            </button>
          )
        })}
      </span>
    </>
  )
}

function Stat({ value, total, label }: { value: number; total: number; label: string }) {
  return (
    <div className="min-w-0">
      <p className="text-sm text-fg-muted"><span className="tabular text-lg font-semibold text-fg">{value}</span>/{total} {label}</p>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-subtle">
        <div className="h-full rounded-full bg-primary" style={{ width: `${(value / Math.max(total, 1)) * 100}%` }} />
      </div>
    </div>
  )
}

export default function GeneralReviewView({ review, analysisId }: { review: GeneralReview; analysisId: string }) {
  const [issue, setIssue] = useState<string | null>(null)
  const [flash, setFlash] = useState<string | null>(null)
  const { fixed, toggle } = useFixed(analysisId)
  const byId = useMemo(() => new Map(review.bullets.map((b) => [b.bullet_id, b])), [review.bullets])

  const issueCounts = new Map<string, number>()
  for (const b of review.bullets) for (const i of b.issues ?? []) issueCounts.set(i, (issueCounts.get(i) ?? 0) + 1)
  const issues = Array.from(issueCounts.entries()).sort((a, b) => b[1] - a[1])
  const toFix = review.bullets.filter((b) => b.rewrite || (b.issues?.length ?? 0) > 0)
  const fine = review.bullets.filter((b) => !toFix.includes(b))
  const shown = (issue ? toFix.filter((b) => b.issues?.includes(issue)) : toFix)
    .sort((a, b) => Number(fixed.includes(a.bullet_id)) - Number(fixed.includes(b.bullet_id)))
  const fixedCount = toFix.filter((b) => fixed.includes(b.bullet_id)).length
  const total = review.bullets.length

  const jump = (id: string) => {
    setIssue(null)
    setFlash(id)
    window.setTimeout(() => document.getElementById(`bullet-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 30)
    window.setTimeout(() => setFlash(null), 2200)
  }

  return (
    <div className="space-y-6">
      <ScoreCard title="Resume review" score={review.overall_score} subScores={review.sub_scores}
        footnote="75 of 100 points come from fixed rules; only Substance uses AI ratings. Your name and contact details are never sent to the AI.">
        {toFix.length > 0 && (
          <p className="text-xs text-fg-muted"><span className="tabular font-medium text-fg">{toFix.length}</span> of {total} bullets {toFix.length === 1 ? 'has' : 'have'} something to fix</p>
        )}
      </ScoreCard>

      {((review.top_actions?.length ?? 0) > 0 || (review.strengths?.length ?? 0) > 0) && (
        <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
          {(review.top_actions?.length ?? 0) > 0 && (
            <section className="card-base">
              <h2 className="text-lg font-semibold text-fg">Fix these first</h2>
              <ol className="mt-3 space-y-3">
                {review.top_actions?.map((a, i) => (
                  <li key={a} className="flex gap-3 text-sm leading-relaxed text-fg">
                    <span className="tabular flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{i + 1}</span>
                    <span className="min-w-0 pt-0.5"><WithBulletLinks text={a} bullets={byId} onJump={jump} /></span>
                  </li>
                ))}
              </ol>
            </section>
          )}
          {(review.strengths?.length ?? 0) > 0 && (
            <section className="card-base">
              <h2 className="text-lg font-semibold text-fg">What&apos;s working</h2>
              <ul className="mt-3 space-y-2.5">
                {review.strengths?.map((s) => (
                  <li key={s} className="flex gap-2 text-sm leading-relaxed text-fg-muted">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden /> {s}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      {(review.findings?.length ?? 0) > 0 && (
        <section className="card-base" data-testid="findings">
          <h2 className="text-lg font-semibold text-fg">Across the whole resume</h2>
          <ul className="mt-3 space-y-2">
            {review.findings?.map((f) => (
              <li key={f.code} className="flex gap-2.5 rounded-md border border-warning/30 bg-warning/5 px-3 py-2.5 text-sm leading-relaxed text-fg">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden /> <span>{f.message}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="card-base space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
          <div>
            <h2 className="text-lg font-semibold text-fg">Bullet by bullet</h2>
            <p className="mt-0.5 flex items-center gap-1 text-xs text-fg-muted">
              <ShieldCheck className="h-3.5 w-3.5 text-success" aria-hidden /> Rewrites never add facts. Blanks are for your real numbers.
            </p>
          </div>
          {toFix.length > 0 && (
            <p className="text-sm text-fg-muted" data-testid="fixed-progress">
              <span className="tabular font-semibold text-fg">{fixedCount}</span> of {toFix.length} fixed
            </p>
          )}
        </div>
        {total > 0 && (
          <div className="grid gap-4 rounded-lg bg-subtle/60 p-3 sm:grid-cols-2" data-testid="bullet-stats">
            <Stat value={review.bullets.filter((b) => !b.issues?.includes('no_metric')).length} total={total} label="show a number or result" />
            <Stat value={review.bullets.filter((b) => !b.issues?.includes('weak_start')).length} total={total} label="open with a strong verb" />
          </div>
        )}
        {issues.length > 0 && (
          <div className="flex flex-wrap gap-1.5" data-testid="issue-filter" role="group" aria-label="Filter bullets by issue">
            {[[null, 'All to fix', toFix.length] as const, ...issues.map(([code, n]) => [code, ISSUE_LABELS[code] ?? code, n] as const)].map(([code, label, n]) => (
              <button key={code ?? 'all'} type="button" onClick={() => setIssue(issue === code ? null : code)} aria-pressed={issue === code}
                className={cn('rounded-full border px-3 py-1 text-xs transition-colors',
                  issue === code ? 'border-primary bg-primary/10 text-primary' : 'border-border text-fg-muted hover:border-border-strong hover:text-fg')}>
                {label} <span className="tabular ml-0.5 opacity-70">{n}</span>
              </button>
            ))}
          </div>
        )}
        <ul className="space-y-3">
          {shown.map((b) => (
            <BulletCard key={b.bullet_id} bullet={b} fixed={fixed.includes(b.bullet_id)} onToggle={() => toggle(b.bullet_id)} flash={flash === b.bullet_id} />
          ))}
        </ul>
        {fine.length > 0 && !issue && (
          <details className="group">
            <summary className="flex cursor-pointer list-none items-center gap-1 text-sm text-fg-muted hover:text-fg [&::-webkit-details-marker]:hidden">
              <ChevronRight className="h-4 w-4 transition-transform group-open:rotate-90" aria-hidden />
              {fine.length} strong {fine.length === 1 ? 'bullet' : 'bullets'}, nothing to change
            </summary>
            <ul className="mt-3 space-y-3">{fine.map((b) => <BulletCard key={b.bullet_id} bullet={b} fixed={false} flash={false} />)}</ul>
          </details>
        )}
        {(review.ungrounded_count ?? 0) > 0 && (
          <p className="text-xs text-fg-subtle">{review.ungrounded_count} extracted {review.ungrounded_count === 1 ? 'bullet' : 'bullets'} didn&apos;t match the text of your file and {review.ungrounded_count === 1 ? 'was' : 'were'} skipped.</p>
        )}
      </section>
    </div>
  )
}
