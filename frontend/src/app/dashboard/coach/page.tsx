'use client'

import { PageHeader } from '@/components/ui'
import { CoachChat } from '@/features/coach/CoachChat'
import { CoachHistory } from '@/features/coach/CoachHistory'
import { useAuth } from '@/features/auth/AuthProvider'

/** Chat with a coach that sees your plan, scores and gaps: your past conversations on the left, the open one on the
 * right. Ask by typing or by voice; replies can be read aloud. The same conversation opens as a panel on every page. */
export default function CoachPage() {
  const { demo } = useAuth()
  return (
    <>
      <PageHeader title="Coach"
        description="Ask about your plan, scores or what to do next, by typing or speaking. It only knows what's in this app." />
      <div className={demo ? 'max-w-3xl' : 'grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]'}>
        {!demo && <CoachHistory />}
        <CoachChat variant="page" />
      </div>
    </>
  )
}
