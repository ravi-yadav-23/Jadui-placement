'use client'

import Link from 'next/link'
import { ArrowLeft } from 'lucide-react'

import InterviewChat from '@/features/interview/components/InterviewChat'
import InterviewReport from '@/features/interview/components/InterviewReport'
import { useInterview } from '@/features/interview/hooks'
import { ErrorBox, Spinner } from '@/features/resume/components/ui'

/** A running interview (a conversation you answer by voice or text), or its report once scored.
 * Refresh-safe: the state lives on the server. */
export default function InterviewSessionPage({ params }: { params: { interviewId: string } }) {
  const interview = useInterview(params.interviewId)
  const data = interview.data

  return (
    <div className="space-y-6">
      <Link href="/dashboard/interview" className="flex items-center gap-1 text-sm text-muted hover:text-fg">
        <ArrowLeft className="h-4 w-4" /> All interviews
      </Link>

      {interview.isLoading && <Spinner label="Loading…" />}
      {interview.error && <ErrorBox error={interview.error} />}
      {data?.status === 'planning' && <Spinner label="Planning your questions…" />}
      {data?.status === 'failed' && <ErrorBox error={new Error(data.error || 'This interview could not start.')} />}
      {data?.status === 'completed' && data.report && (
        <div className="mx-auto max-w-3xl"><InterviewReport interview={data} report={data.report} /></div>
      )}
      {data?.status === 'active' && <InterviewChat interview={data} />}
    </div>
  )
}
