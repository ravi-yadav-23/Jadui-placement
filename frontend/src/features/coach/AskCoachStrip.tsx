'use client'

import { MessageSquare } from 'lucide-react'

import { useCoach } from './CoachPanel'

/** "Ask the coach about this": on a report page, the coach is sent this page's results with the question. */
export function AskCoachStrip({ questions, title = 'Questions about this result?' }: { questions: string[]; title?: string }) {
  const { ask } = useCoach()
  return (
    <section className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-border bg-primary-soft px-4 py-3"
      data-testid="ask-coach-strip">
      <p className="flex items-center gap-2 text-sm font-medium text-primary-soft-fg">
        <MessageSquare className="h-4 w-4" aria-hidden /> {title}
      </p>
      <div className="flex flex-wrap gap-2">
        {questions.map((q) => (
          <button key={q} type="button" onClick={() => ask(q)}
            className="rounded-full border border-border bg-surface px-3 py-1 text-sm hover:border-border-strong">{q}</button>
        ))}
      </div>
    </section>
  )
}
