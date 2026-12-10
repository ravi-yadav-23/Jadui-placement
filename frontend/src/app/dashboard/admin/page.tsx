'use client'

import { useState } from 'react'
import { Check, Copy } from 'lucide-react'

import { Badge, Card, CardHeader, Notice, PageHeader, Segmented, Spinner } from '@/components/ui'
import { useMe, useMetrics } from '@/features/metrics/hooks'
import type { MetricsReport } from '@/lib/api/types'
import { cn } from '@/lib/utils'

const fmt = (v: number | null | undefined, unit = '') => (v === null || v === undefined ? '–' : `${v}${unit}`)
const ms = (v: number | null | undefined) => (v === null || v === undefined ? '–' : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`)

/** Measured metrics from production, for admins. Every number is computed from real data; resume lines show their evidence. */
export default function AdminMetricsPage() {
  const me = useMe()
  const [days, setDays] = useState<7 | 30 | 90>(30)
  const metrics = useMetrics(days, Boolean(me.data?.admin))
  if (me.isLoading) return <Spinner label="Loading…" />
  if (!me.data?.admin) return <Notice tone="neutral">This page is for admins.</Notice>
  return (
    <>
      <PageHeader title="Measured metrics" description="Computed from production data: users, outcomes, AI reliability, API latency and real-user page speed. Nothing typed in by hand."
        actions={<Segmented<7 | 30 | 90> size="sm" label="Period" value={days} onChange={setDays}
          options={[{ value: 7, label: '7 days' }, { value: 30, label: '30 days' }, { value: 90, label: '90 days' }]} />} />
      {metrics.isLoading && <Spinner label="Crunching the numbers…" />}
      {metrics.error && <Notice>{metrics.error.message}</Notice>}
      {metrics.data && <Report r={metrics.data} />}
    </>
  )
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-fg-subtle">{label}</p>
      <p className="tabular mt-1.5 text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-fg-muted">{hint}</p>}
    </Card>
  )
}

function Report({ r }: { r: MetricsReport }) {
  const lcp = r.vitals.find((v) => v.name === 'LCP')
  const inp = r.vitals.find((v) => v.name === 'INP')
  return (
    <div className="space-y-6">
      <ResumeLines r={r} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile label="Users" value={String(r.users.total)} hint={`${r.users.active_7d} active this week · ${r.users.new} new`} />
        <Tile label="Week-1 retention" value={fmt(r.users.d7_retention_pct, '%')} hint={`of ${r.users.d7_eligible} users old enough`} />
        <Tile label="Study tasks done" value={fmt(r.study.completion_pct, '%')} hint={`${r.study.tasks_done} of ${r.study.tasks_due} due · ${r.study.hours_done} h`} />
        <Tile label="AI requests answered" value={fmt(r.llm.requests_ok_pct, '%')} hint={`${r.llm.calls} calls · ${r.llm.recovered} saved by fallback`} />
        <Tile label="API p95" value={ms(r.api.p95_ms)} hint={`p50 ${ms(r.api.p50_ms)} · ${r.api.requests} requests`} />
        <Tile label="Server errors" value={fmt(r.api.error_pct, '%')} hint="share of API requests (5xx)" />
        <Tile label="Page load (LCP p75)" value={ms(lcp?.p75)} hint={`${lcp?.samples ?? 0} real page loads · ${fmt(lcp?.good_pct, '%')} good`} />
        <Tile label="Responsiveness (INP p75)" value={ms(inp?.p75)} hint={`${inp?.samples ?? 0} samples`} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Outcomes" description="First vs latest result, for users with at least two." />
          <dl className="divide-y divide-border text-sm">
            {[
              ['Resume reviews', r.resume_reviews],
              ['Mock interviews', r.interviews],
            ].map(([label, o]) => {
              const out = o as MetricsReport['interviews']
              return (
                <div key={label as string} className="grid grid-cols-[1fr_auto] gap-1 px-5 py-3">
                  <dt className="font-medium">{label as string}</dt>
                  <dd className="tabular text-right">{out.count} done · avg {fmt(out.average)}</dd>
                  <dd className="col-span-2 text-xs text-fg-muted">
                    {out.users_with_two
                      ? `${out.users_with_two} users with 2+: average change ${out.average_gain! > 0 ? '+' : ''}${out.average_gain}, ${out.improved_pct}% improved`
                      : 'No user has two yet.'}
                  </dd>
                </div>
              )
            })}
            <div className="grid grid-cols-[1fr_auto] px-5 py-3"><dt className="font-medium">Coach questions</dt><dd className="tabular">{r.coach_messages}</dd></div>
            <div className="px-5 py-3">
              <dt className="font-medium">Activation</dt>
              <dd className="mt-1 flex flex-wrap gap-1.5">
                {Object.entries(r.users.activation).map(([k, v]) => <Badge key={k}>{k.replaceAll('_', ' ')} {fmt(v, '%')}</Badge>)}
              </dd>
            </div>
          </dl>
        </Card>
        <Table title="AI calls by feature" head={['Feature', 'Calls', 'OK', 'p50', 'p95', 'Tokens']}
          rows={r.llm.by_purpose.map((p) => [p.purpose, p.calls, fmt(p.ok_pct, '%'), ms(p.p50_ms), ms(p.p95_ms), fmt(p.avg_tokens)])}
          foot={`Tokens per mock interview ${fmt(r.llm.tokens_per_interview)} · per resume review ${fmt(r.llm.tokens_per_review)}`} />
        <Table title="AI models" head={['Model', 'Calls', 'OK', 'Share of answers']}
          rows={r.llm.by_model.map((m) => [m.model, m.calls, fmt(m.ok_pct, '%'), fmt(m.share_of_answers_pct, '%')])} />
        <Table title="Core Web Vitals (real users)" head={['Vital', 'Samples', 'p75', 'Good']}
          rows={r.vitals.map((v) => [v.name, v.samples, v.name === 'CLS' ? fmt(v.p75 === null ? null : v.p75 / 1000) : ms(v.p75), fmt(v.good_pct, '%')])} />
      </div>
      <Table title="API endpoints (server time)" head={['Route', 'Requests', 'p50', 'p95', 'p99', '5xx']}
        rows={r.api.routes.map((x) => [<code key="c" className="text-xs">{x.route}</code>, x.count, ms(x.p50_ms), ms(x.p95_ms), ms(x.p99_ms), fmt(x.error_pct, '%')])}
        empty="No requests recorded yet. Timings are written once a minute after the metrics migration has run." />
      <p className="text-xs text-fg-subtle">Generated {new Date(r.generated_at).toLocaleString('en-IN')} · the same report as a file: <code>backend/scripts/metrics_report.py</code></p>
    </div>
  )
}

function ResumeLines({ r }: { r: MetricsReport }) {
  const [copied, setCopied] = useState<number | null>(null)
  return (
    <Card>
      <CardHeader title="Resume lines" description="Drafted from the numbers above. Only use one once it says Ready: the sample is then big enough to stand behind." />
      <ul className="divide-y divide-border">
        {(r.resume_lines ?? []).map((line, i) => (
          <li key={i} className="flex items-start gap-3 px-5 py-3">
            <div className="min-w-0 flex-1">
              <p className={cn('text-sm', !line.ready && 'text-fg-muted')}>{line.text}</p>
              <p className="mt-0.5 text-xs text-fg-subtle">{line.sample}{line.needs ? ` · needs ${line.needs}` : ''}</p>
            </div>
            {line.ready ? <Badge tone="success">Ready</Badge> : <Badge>Not yet</Badge>}
            <button type="button" aria-label="Copy line" title="Copy" className="rounded p-1 text-fg-subtle hover:bg-subtle hover:text-fg"
              onClick={() => { navigator.clipboard?.writeText(line.text); setCopied(i); setTimeout(() => setCopied(null), 1500) }}>
              {copied === i ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4" />}
            </button>
          </li>
        ))}
        {!r.resume_lines?.length && <li className="px-5 py-4 text-sm text-fg-muted">No data yet.</li>}
      </ul>
    </Card>
  )
}

function Table({ title, head, rows, foot, empty = 'No data yet.' }: { title: string; head: string[]; rows: React.ReactNode[][]; foot?: string; empty?: string }) {
  return (
    <Card className="overflow-hidden">
      <CardHeader title={title} />
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="border-b border-border text-left text-xs text-fg-subtle">{head.map((h, i) => <th key={h} className={cn('px-5 py-2 font-medium', i > 0 && 'text-right')}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-border">
            {rows.map((row, i) => <tr key={i}>{row.map((c, j) => <td key={j} className={cn('tabular px-5 py-2', j > 0 && 'text-right text-fg-muted')}>{c}</td>)}</tr>)}
            {!rows.length && <tr><td colSpan={head.length} className="px-5 py-4 text-fg-muted">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {foot && <p className="border-t border-border px-5 py-2.5 text-xs text-fg-muted">{foot}</p>}
    </Card>
  )
}
