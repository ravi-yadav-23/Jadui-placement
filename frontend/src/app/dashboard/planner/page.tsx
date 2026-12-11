'use client'

import { useRouter, useSearchParams } from 'next/navigation'
import { Suspense } from 'react'
import { CalendarCheck, RefreshCw, SlidersHorizontal } from 'lucide-react'

import { Button, ButtonLink, EmptyState, Notice, PageHeader, Spinner, Tabs } from '@/components/ui'
import { useCurrentPlan, usePlannerProfile, useReplan } from '@/features/planner/hooks'
import { CheckinCard, ProgressView, RoadmapView, TailoringCard, WeekView } from '@/features/planner/components/PlanViews'
import Link from 'next/link'
import { formatDay } from '@/lib/utils'
import { UpdatingBadge } from '@/components/ui/UpdatingBadge'
import { CatchUpCard } from '@/features/planner/components/CatchUpCard'
import { FitCard, PlanEndCard } from '@/features/planner/components/PlanChoices'
import { CatchUpWeekCard, ChangesCard, ForecastBadge } from '@/features/planner/components/LiveCards'
import { CalendarButton, DrivesCard } from '@/features/planner/components/DrivesCard'
import { useAuth } from '@/features/auth/AuthProvider'

type Tab = 'week' | 'roadmap' | 'progress'

export default function PlannerPage() {
  return <Suspense fallback={<Spinner label="Loading…" />}><Planner /></Suspense>
}

function Planner() {
  const plan = useCurrentPlan()
  const replan = useReplan()
  const profile = usePlannerProfile()
  const { demo } = useAuth()
  const router = useRouter()
  const params = useSearchParams()
  const tab = (params.get('tab') as Tab) || 'week'
  const setTab = (t: Tab) => router.replace(t === 'week' ? '/dashboard/planner' : `/dashboard/planner?tab=${t}`, { scroll: false })

  if (plan.isLoading) return <Spinner label="Loading your plan…" />
  if (plan.error) return <Notice>{plan.error.message}</Notice>
  if (!plan.data) {
    return (
      <>
        <PageHeader title="Planner" />
        <EmptyState icon={<CalendarCheck className="h-6 w-6" />} title="Build your study plan"
          description="Five short questions (your goal, level, time and skills) turn into a dated roadmap across DSA, CS fundamentals, system design and projects."
          action={<ButtonLink href="/dashboard/planner/setup">Start (about 3 minutes)</ButtonLink>} />
      </>
    )
  }

  const data = plan.data
  const oldAnswers = Boolean(profile.data?.profile && (profile.data.profile.questionnaire_version ?? 1) < 2)
  const saved = plan.isPlaceholderData   // last visit's copy on screen while the fresh one loads
  return (
    <>
      <PageHeader title="Planner"
        description={<>Target {formatDay(data.target_date)} · {data.hours_per_week} h/week usable <ForecastBadge plan={data} /></>}
        actions={demo ? <span className="text-xs text-fg-subtle" data-testid="demo-note">Demo: re-planning and editing are switched off</span> : <>
          {saved && <UpdatingBadge />}
          <Button variant="secondary" size="sm" onClick={() => replan.mutate()} loading={replan.isPending} disabled={saved} title="Rebuild the coming days from today">
            {!replan.isPending && <RefreshCw className="h-3.5 w-3.5" />} Re-plan
          </Button>
          <CalendarButton />
          <ButtonLink href="/dashboard/planner/setup" variant="secondary" size="sm"><SlidersHorizontal className="h-3.5 w-3.5" /> Edit answers</ButtonLink>
        </>} />
      {oldAnswers && !demo && (
        <Notice tone="warning" className="mb-6" data-testid="check-answers">
          <p>Your plan was made when some setup answers came pre-filled (like your coding language and how comfortable
            you are with it). If any of them aren&apos;t yours, the plan is built on a guess.</p>
          <ButtonLink href="/dashboard/planner/setup" size="sm" variant="secondary" className="mt-2">Check my answers</ButtonLink>
        </Notice>
      )}
      {data.ended && !saved && !demo && <div className="mb-6"><PlanEndCard plan={data} /></div>}
      {data.changes && !saved && !demo && <div className="mb-6"><ChangesCard plan={data} /></div>}
      {(data.catch_up_mode || data.catch_up_offer) && !saved && !demo && <div className="mb-6"><CatchUpWeekCard plan={data} /></div>}
      {data.catch_up && !saved && !demo && <div className="mb-6"><CatchUpCard catchUp={data.catch_up} onTrack={data.feasibility.on_track || data.fit_choice_due} /></div>}
      {data.fit_choice_due && !saved && !demo && <div className="mb-6"><FitCard plan={data} /></div>}
      {data.checkin_due && !saved && !demo && <div className="mb-6"><CheckinCard /></div>}
      {data.tailoring?.status === 'pending' && tab === 'week' && <div className="mb-6"><TailoringCard plan={data} /></div>}
      {!!data.new_gaps?.length && !demo && (
        <Notice tone="warning" className="mb-6">
          New gaps since you made this plan: <span className="font-medium">{data.new_gaps.join(', ')}</span>.{' '}
          <Link href="/dashboard/planner/setup" className="font-medium underline">Add them to your plan</Link>
        </Notice>
      )}
      <div className="mb-6">
        <Tabs<Tab> value={tab} onChange={setTab} tabs={[
          { value: 'week', label: 'This week' }, { value: 'roadmap', label: 'Roadmap' }, { value: 'progress', label: 'Progress' }]} />
      </div>
      {tab === 'week' && !saved && <div className="mb-6"><DrivesCard plan={data} readOnly={demo} /></div>}
      {tab === 'week' && <WeekView readOnly={demo || saved || data.tailoring?.status === 'pending'}
        placeholder={saved ? data.upcoming_tasks ?? [] : undefined} />}
      {tab === 'roadmap' && <RoadmapView plan={data} />}
      {tab === 'progress' && <ProgressView plan={data} />}
    </>
  )
}
