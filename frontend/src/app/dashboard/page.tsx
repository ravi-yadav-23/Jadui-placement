'use client'

import Link from 'next/link'
import { ArrowRight, Check, FileText, Mic, CalendarCheck, MessageSquare, Sparkles } from 'lucide-react'

import { Badge, Button, ButtonLink, Card, CardHeader, EmptyState, Progress, Skeleton, Notice } from '@/components/ui'
import { SetupSteps, WelcomeScreen } from '@/features/dashboard/Welcome'
import { useAuth } from '@/features/auth/AuthProvider'
import { useDashboard } from '@/features/coach/hooks'
import { useCoach } from '@/features/coach/CoachPanel'
import { InsightsRow, JourneyCard, StudyHeatmap, SubjectsCard } from '@/features/dashboard/ConnectedCards'
import { InterviewTrendChart, KpiRow, WeeklyStudyChart } from '@/features/dashboard/Charts'
import { CatchUpCard } from '@/features/planner/components/CatchUpCard'
import { UpdatingBadge } from '@/components/ui/UpdatingBadge'
import { TaskRow } from '@/features/planner/components/TaskRow'
import type { DashboardOverview } from '@/lib/api/types'
import { cn, formatMinutes, scoreTone, timeAgo } from '@/lib/utils'

const ACTIVITY_ICON = { resume: FileText, interview: Mic, plan: CalendarCheck, tasks: Check } as const

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

/** Today: what to do now, how ready you are, and what happened recently. */
export default function TodayPage() {
  const { user } = useAuth()
  const dashboard = useDashboard()
  const data = dashboard.data
  const { setOpen } = useCoach()

  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-fg-muted">{new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
          <h1 className="mt-1 text-2xl">{greeting()}, {user?.name}</h1>
          {dashboard.isPlaceholderData && <div className="mt-2"><UpdatingBadge /></div>}
        </div>
        <Button size="sm" onClick={() => setOpen(true)}>
          <MessageSquare className="h-3.5 w-3.5" /> Ask coach
        </Button>
      </header>

      {dashboard.error && <Notice className="mb-6">{dashboard.error.message}</Notice>}
      {!data && !dashboard.error && <LoadingState />}
      {data && data.setup.every((s) => !s.done) && <WelcomeScreen steps={data.setup} name={user?.name} />}
      {data && data.setup.some((s) => s.done) && (
        <div className="space-y-6">
          <KpiRow data={data} />
          {data.catch_up && !dashboard.isPlaceholderData && <CatchUpCard catchUp={data.catch_up} compact />}
          {data.setup.some((s) => !s.done) && <SetupSteps steps={data.setup} compact />}
          <InsightsRow insights={data.insights ?? []} />
          {data.journey && <JourneyCard journey={data.journey} />}
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
            <div className="min-w-0 space-y-6">
              <TodayTasks data={data} readOnly={dashboard.isPlaceholderData} />
              {data.journey && studyWeeks(data).length > 1 && <WeeklyStudyChart weeks={studyWeeks(data)} />}
              {data.journey && (data.heatmap ?? []).some((d) => d.minutes > 0) && <StudyHeatmap days={data.heatmap ?? []} />}
            </div>
            <div className="min-w-0 space-y-6">
              <ReadinessCard data={data} />
              {(data.interviews?.length ?? 0) > 0 && <InterviewTrendChart points={data.interviews ?? []} />}
              <NextActions data={data} />
            </div>
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <SubjectsCard subjects={data.subjects ?? []} />
            <div className="min-w-0 space-y-6">
              {data.open_gaps.length > 0 && <GapsCard data={data} />}
              <ActivityCard data={data} />
            </div>
          </div>
        </div>
      )}
    </>
  )
}

/** Weekly study, starting from the first week that had anything planned or done (no empty weeks before the plan). */
function studyWeeks(data: DashboardOverview) {
  const weeks = data.weekly ?? []
  const first = weeks.findIndex((w) => w.planned_minutes > 0 || w.done_minutes > 0)
  return first === -1 ? [] : weeks.slice(first)
}

function LoadingState() {
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <Skeleton className="h-72" />
      <Skeleton className="h-72" />
    </div>
  )
}

function TodayTasks({ data, readOnly = false }: { data: DashboardOverview; readOnly?: boolean }) {
  const today = data.today
  const tasks = today.today ?? []
  const left = tasks.filter((t) => t.status === 'todo')
  const minutesLeft = left.reduce((sum, t) => sum + t.minutes, 0)
  return (
    <Card>
      <CardHeader title="Today's tasks"
        description={today.has_plan ? (left.length ? `${left.length} left · about ${formatMinutes(minutesLeft)}` : 'All done for today') : undefined}
        action={today.has_plan ? <ButtonLink href="/dashboard/planner" variant="ghost" size="sm">Planner <ArrowRight className="h-3.5 w-3.5" /></ButtonLink> : undefined} />
      <div className="px-5 py-2">
        {!today.has_plan && (
          <EmptyState className="my-3" icon={<CalendarCheck className="h-6 w-6" />} title="No study plan yet"
            description="Answer five short questions about your goal and your time; you get a day-by-day plan."
            action={<ButtonLink href="/dashboard/planner/setup">Create my plan</ButtonLink>} />
        )}
        {today.has_plan && tasks.length === 0 && (
          <p className="py-6 text-center text-sm text-fg-muted">Nothing planned today: it&apos;s a rest day or a busy day you marked.</p>
        )}
        {today.has_plan && tasks.length > 0 && (
          <ul className="divide-y divide-border">{tasks.map((t) => <TaskRow key={t.id} task={t} readOnly={readOnly} />)}</ul>
        )}
      </div>
    </Card>
  )
}

function ReadinessCard({ data }: { data: DashboardOverview }) {
  const { readiness } = data
  return (
    <Card data-testid="readiness">
      <div className="flex items-baseline justify-between px-5 pt-4">
        <h2 className="text-md">Readiness breakdown</h2>
        <span className="tabular text-sm text-fg-muted">{readiness.score === null ? 'Not enough data' : `${readiness.score} / 100`}</span>
      </div>
      {readiness.score === null ? (
        <>
          <p className="px-5 pt-1 text-sm text-fg-muted">Your score appears once two of these have data:</p>
          <ul className="space-y-2 px-5 py-4">
            {readiness.parts.map((part) => (
              <li key={part.key} className="flex items-center gap-2.5 text-sm">
                {part.value === null
                  ? <span className="h-4 w-4 shrink-0 rounded-full border-2 border-dashed border-border-strong" aria-hidden />
                  : <Check className="h-4 w-4 shrink-0 text-success" aria-label="Has data" />}
                <span className="flex-1">{part.label}</span>
                <span className="text-xs text-fg-subtle">{part.value === null ? part.detail : `${part.value}`}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
      <ul className="space-y-3 px-5 py-4">
        {readiness.parts.map((part) => (
          <li key={part.key}>
            <div className="flex items-baseline justify-between text-sm">
              <span>{part.label} <span className="text-xs text-fg-subtle">· {part.weight}%</span></span>
              <span className="tabular font-medium">{part.value ?? '—'}</span>
            </div>
            <Progress value={part.value ?? 0} tone={part.value === null ? 'neutral' : scoreTone(part.value)} className="mt-1.5" label={part.label} />
            <p className="mt-1 text-xs text-fg-subtle">{part.detail}</p>
          </li>
        ))}
      </ul>
      )}
      <details className="border-t border-border px-5 py-3 text-xs text-fg-muted">
        <summary className="cursor-pointer select-none">How is this calculated?</summary>
        <p className="mt-1.5">{readiness.formula}</p>
      </details>
    </Card>
  )
}

function NextActions({ data }: { data: DashboardOverview }) {
  const setupHrefs = new Set(data.setup.filter((s) => !s.done).map((s) => s.href))
  const actions = data.next_actions.filter((a) => !setupHrefs.has(a.href))
  if (!actions.length) return null
  return (
    <Card>
      <CardHeader title="Suggested next" />
      <ul className="divide-y divide-border">
        {actions.map((a) => (
          <li key={a.label}>
            <Link href={a.href} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-subtle">
              <span>
                <span className="block text-sm font-medium">{a.label}</span>
                <span className="block text-xs text-fg-muted">{a.reason}</span>
              </span>
              <ArrowRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function ActivityCard({ data }: { data: DashboardOverview }) {
  return (
    <Card>
      <CardHeader title="Recent activity" />
      {data.activity.length === 0 ? (
        <p className="px-5 py-6 text-sm text-fg-muted">Your reviews, interviews and finished tasks will show up here.</p>
      ) : (
        <ul className="px-5 py-2">
          {data.activity.map((item, i) => {
            const Icon = ACTIVITY_ICON[item.kind as keyof typeof ACTIVITY_ICON] ?? Sparkles
            const body = (
              <span className="flex items-center gap-3 py-2">
                <Icon className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
                <span className="min-w-0 flex-1 truncate text-sm">{item.title}</span>
                <span className="shrink-0 text-xs text-fg-subtle">{timeAgo(item.at)}</span>
              </span>
            )
            return <li key={i}>{item.href ? <Link href={item.href} className="block hover:text-primary">{body}</Link> : body}</li>
          })}
        </ul>
      )}
    </Card>
  )
}

function GapsCard({ data }: { data: DashboardOverview }) {
  const { ask } = useCoach()
  const source = { jd_match: 'JD match', resume_review: 'Resume', interview: 'Interview' } as Record<string, string>
  return (
    <Card>
      <CardHeader title="Open skill gaps" description="Found by your resume review, JD matches and mock interviews. Click one to ask the coach." />
      {data.open_gaps.length === 0 ? (
        <p className="px-5 py-6 text-sm text-fg-muted">No open gaps. Run a JD match or a mock interview to find what to work on.</p>
      ) : (
        <ul className="flex flex-wrap gap-2 px-5 py-4">
          {data.open_gaps.map((g) => (
            <li key={g.skill}>
              <button type="button" onClick={() => ask(`How do I close my gap in ${g.skill}? Is it in my plan?`)} title="Ask the coach about this gap">
                <Badge tone="warning" className="px-2 py-1 hover:ring-1 hover:ring-warning">{g.skill} <span className="font-normal opacity-70">· {source[g.source] ?? g.source}</span></Badge>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
