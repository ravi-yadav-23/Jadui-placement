'use client'

import { Card, CardHeader, PageHeader } from '@/components/ui'
import Link from 'next/link'
import { Trash2 } from 'lucide-react'

import { ScoreLine } from '@/features/dashboard/Charts'
import { useAnalyses, useDeleteResume, useResumes } from '@/features/resume/hooks'
import UploadDropzone from '@/features/resume/components/UploadDropzone'
import { ErrorBox, Spinner, StatusBadge, formatDate, scoreColor } from '@/features/resume/components/ui'
import { useAuth } from '@/features/auth/AuthProvider'
import { cn } from '@/lib/utils'

/** Resume library: upload a version, open a version, see recent analyses. */
export default function ResumeLibraryPage() {
  const resumes = useResumes()
  const analyses = useAnalyses()
  const remove = useDeleteResume()
  const { demo } = useAuth()
  const titles = Object.fromEntries((resumes.data ?? []).map((r) => [r.id, r.title]))
  // General reviews only: a JD match score depends on the job, so it can't be compared across versions.
  const reviews = (analyses.data ?? [])
    .filter((a) => a.mode === 'general' && a.status === 'done' && a.overall_score != null)
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
  const latestScore: Record<string, number> = {}
  for (const a of reviews) latestScore[a.resume_id] = a.overall_score as number
  const history = reviews.slice(-12)

  return (
    <div className="space-y-8">
      <PageHeader title="Resume" description="See how parsers read your resume, get bullet-by-bullet feedback, and match it against real job descriptions." />

      <UploadDropzone />

      {history.length > 1 && (
        <Card data-testid="score-history">
          <CardHeader title="Review score over time"
            description={history.length > 1
              ? `${history[0].overall_score} → ${history[history.length - 1].overall_score} across your last ${history.length} general reviews`
              : 'Upload an improved version and review it again to see the trend.'} />
          <ScoreLine height="h-32" points={history.map((a) => ({ id: a.id, score: a.overall_score as number, at: a.created_at, label: titles[a.resume_id] ?? 'resume' }))} />
        </Card>
      )}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-fg">Your resumes</h2>
        {resumes.isLoading && <Spinner label="Loading…" />}
        {resumes.error && <ErrorBox error={resumes.error} />}
        {resumes.data?.length === 0 && <p className="text-sm text-muted">No resumes yet. Upload one above.</p>}
        <ul className="grid gap-3 sm:grid-cols-2">
          {resumes.data?.map((resume) => (
            <li key={resume.id} className="card-base flex items-start justify-between gap-3 p-4">
              <Link href={`/dashboard/resume/${resume.id}`} className="min-w-0 flex-1">
                <p className="truncate font-medium text-fg hover:text-primary">{resume.title}</p>
                <p className="mt-1 flex items-center gap-2 text-xs text-muted">
                  {formatDate(resume.created_at)} <StatusBadge status={resume.status} />
                  {latestScore[resume.id] != null && (
                    <span className="tabular">Review <b className={scoreColor(latestScore[resume.id])}>{latestScore[resume.id]}</b></span>
                  )}
                </p>
              </Link>
              {!demo && <button
                title="Delete resume"
                className="text-muted hover:text-error"
                onClick={() => confirm(`Delete "${resume.title}" and its analyses?`) && remove.mutate(resume.id)}
              >
                <Trash2 className="h-4 w-4" />
              </button>}
            </li>
          ))}
        </ul>
      </section>

      {(analyses.data?.length ?? 0) > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold text-fg">Recent analyses</h2>
          <ul className="space-y-2">
            {analyses.data?.slice(0, 10).map((a) => (
              <li key={a.id}>
                <Link href={`/dashboard/resume/analysis/${a.id}`}
                  className="card-base flex items-center justify-between p-3 hover:border-primary/50">
                  <span className="text-sm text-fg">
                    {a.mode === 'jd' ? 'JD match' : 'General review'} · {titles[a.resume_id] ?? 'resume'}
                    <span className="ml-2 text-xs text-muted">{formatDate(a.created_at)}</span>
                  </span>
                  {a.overall_score != null
                    ? <span className={cn('font-bold', scoreColor(a.overall_score))}>{a.overall_score}</span>
                    : <StatusBadge status={a.status} />}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
