'use client'

import { PageHeader } from '@/components/ui'
import { CoachChat } from '@/features/coach/CoachChat'

/** Chat with a coach that sees your plan, scores and gaps. The same conversation opens as a panel on every page. */
export default function CoachPage() {
  return (
    <>
      <PageHeader title="Coach"
        description="Ask about your plan, scores or what to do next. It only knows what's in this app. Open it from any page with “Ask coach”." />
      <CoachChat variant="page" />
    </>
  )
}
