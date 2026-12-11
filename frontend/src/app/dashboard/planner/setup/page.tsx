import { Suspense } from 'react'

import { Spinner } from '@/components/ui'
import { SetupWizard } from '@/features/planner/components/SetupWizard'

export default function PlannerSetupPage() {
  return <Suspense fallback={<Spinner label="Loading…" />}><SetupWizard /></Suspense>
}
