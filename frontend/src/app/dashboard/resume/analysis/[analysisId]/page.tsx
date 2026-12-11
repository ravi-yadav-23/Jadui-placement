'use client'

import Link from 'next/link'
import { ArrowLeft } from 'lucide-react'

import GeneralReviewView from '@/features/resume/components/GeneralReviewView'
import JdMatchView from '@/features/resume/components/JdMatchView'
import { ErrorBox, Spinner, formatDate } from '@/features/resume/components/ui'
import VersionCompare from '@/features/resume/components/VersionCompare'
import { useAnalysis } from '@/features/resume/hooks'
import { AskCoachStrip } from '@/features/coach/AskCoachStrip'

/** Results of one analysis. Polls while the background job is running. */
export default function AnalysisPage({ params }: { params: { analysisId: string } }) {
  const analysis = useAnalysis(params.analysisId)
  const data = analysis.data

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      {data && (
        <Link href={`/dashboard/resume/${data.resume_id}`} className="flex items-center gap-1 text-sm text-muted hover:text-fg">
          <ArrowLeft className="h-4 w-4" /> Back to resume
        </Link>
      )}
      {analysis.error && <ErrorBox error={analysis.error} />}
      {(analysis.isLoading || data?.status === 'queued' || data?.status === 'running') && (
        <Spinner label={data?.mode === 'jd' ? 'Matching your bullets to each requirement…' : 'Reviewing every bullet…'} />
      )}
      {data?.status === 'failed' && <ErrorBox error={new Error(data.error || 'The analysis failed. Please try again.')} />}

      {data?.status === 'done' && data.result && (
        <>
          <AskCoachStrip title={data.result.kind === 'jd' ? 'Ask the coach about this match' : 'Ask the coach about this review'}
            questions={data.result.kind === 'jd'
              ? ['Which gaps matter most for this job?', 'Should I add the missing skills to my plan?']
              : ['What should I fix first?', 'Help me rewrite my weakest bullet']} />
          {data.result.kind === 'jd' ? <JdMatchView match={data.result} analysisId={data.id} marked={data.marked} /> : <GeneralReviewView review={data.result} analysisId={data.id} marked={data.marked} />}
          <VersionCompare current={data} />
          <p className="text-xs text-fg-subtle"
            title={`Model ${data.model ?? 'n/a'}; prompts ${Object.entries(data.prompt_versions ?? {}).map(([name, version]) => `${name} ${version}`).join(', ')}`}>
            Reviewed {formatDate(data.completed_at ?? data.created_at)}
          </p>
        </>
      )}
    </div>
  )
}
