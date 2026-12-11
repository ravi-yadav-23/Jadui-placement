/** React Query hooks for the planner. Every change refreshes the plan, its tasks and the Today dashboard. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'

import { useAuth } from '@/features/auth/AuthProvider'
import { api, ApiError } from '@/lib/api/client'
import { readSnapshot, removeSnapshot, writeSnapshot } from '@/lib/snapshot'
import { isoDate } from '@/lib/utils'
import type { CalendarLink, CheckinRequest, Drive, PlanAdjust, PlanDetail, PlannerProfile, PlanPreview, PlanTask, ProfileResponse, TaskFeedback } from '@/lib/api/types'

export const plannerKeys = {
  profile: ['planner-profile'] as const,
  plan: ['plan'] as const,
  tasks: (start: string, end: string) => ['plan-tasks', start, end] as const,
}

export function addDays(iso: string, days: number) {
  const d = new Date(`${iso}T00:00:00`)
  d.setDate(d.getDate() + days)
  return isoDate(d)
}

function useInvalidatePlanner() {
  const client = useQueryClient()
  return () => {
    client.invalidateQueries({ queryKey: plannerKeys.plan })
    client.invalidateQueries({ queryKey: ['plan-tasks'] })
    client.invalidateQueries({ queryKey: ['dashboard'] })
  }
}

export function usePlannerProfile() {
  return useQuery({ queryKey: plannerKeys.profile, queryFn: () => api<ProfileResponse>('/planner/profile') })
}

/** The plan response carries the next days' tasks; put them in the week's cache so the page needs one request. */
function seedWeek(client: ReturnType<typeof useQueryClient>, plan: PlanDetail) {
  const start = isoDate()
  const end = addDays(start, 6)
  const week = (plan.upcoming_tasks ?? []).filter((t) => t.date >= start && t.date <= end)
  client.setQueryData(plannerKeys.tasks(start, end), week)
}

/**
 * The active plan, or null if the user has none yet (404 is a normal state here).
 * Opens instantly with the copy from the last visit (`isPlaceholderData`) while the fresh one loads.
 */
export function useCurrentPlan() {
  const client = useQueryClient()
  const { user } = useAuth()
  const wasPending = useRef(false)
  return useQuery({
    queryKey: plannerKeys.plan,
    placeholderData: () => readSnapshot<PlanDetail>(user?.id, 'plan'),
    queryFn: async () => {
      try {
        const plan = await api<PlanDetail>('/plans/current')
        seedWeek(client, plan)
        writeSnapshot(user?.id, 'plan', plan)
        // Tailoring rebuilds the topics: refresh everything that shows tasks once it lands.
        const pending = plan.tailoring?.status === 'pending'
        if (wasPending.current && !pending) client.invalidateQueries({ queryKey: ['dashboard'] })
        wasPending.current = pending
        return plan
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          removeSnapshot('plan')
          return null
        }
        throw error
      }
    },
    // The AI tailoring runs for a few seconds after the plan is created: check back until it lands.
    refetchInterval: (query) => (query.state.data?.tailoring?.status === 'pending' ? 3000 : false),
  })
}

/** `placeholder`: tasks from the last visit's plan, shown (without fetching) until the fresh plan seeds this week. */
export function usePlanTasks(start: string, end: string, enabled = true, placeholder?: PlanTask[]) {
  return useQuery({
    queryKey: plannerKeys.tasks(start, end),
    queryFn: () => api<PlanTask[]>(`/plans/current/tasks?start=${start}&end=${end}`),
    enabled: enabled && !placeholder,
    placeholderData: placeholder?.filter((t) => t.date >= start && t.date <= end),
    staleTime: 30_000,
  })
}

export function usePreviewPlan() {
  return useMutation({
    mutationFn: (profile: PlannerProfile) => api<PlanPreview>('/plans/preview', { method: 'POST', body: JSON.stringify(profile) }),
  })
}

export function useCreatePlan() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (profile: PlannerProfile) => api<PlanDetail>('/plans', { method: 'POST', body: JSON.stringify(profile) }),
    onSuccess: (plan) => {
      client.setQueryData(plannerKeys.plan, plan)
      seedWeek(client, plan)
      client.invalidateQueries({ queryKey: plannerKeys.profile })
      client.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}

/** New answers for the SAME plan: ticked work, finished topics and history are kept; the coming days re-plan. */
export function useUpdatePlan() {
  const client = useQueryClient()
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: (profile: PlannerProfile) => api<PlanDetail>('/plans/current', { method: 'PUT', body: JSON.stringify(profile) }),
    onSuccess: (plan) => {
      client.setQueryData(plannerKeys.plan, plan)
      seedWeek(client, plan)
      invalidate()
      client.invalidateQueries({ queryKey: plannerKeys.profile })
    },
  })
}

/** One-click changes: a new target date, or more minutes a day. Progress is kept. */
export function useAdjustPlan() {
  const client = useQueryClient()
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: (change: PlanAdjust) => api<PlanDetail>('/plans/current', { method: 'PATCH', body: JSON.stringify(change) }),
    onSuccess: (plan) => { client.setQueryData(plannerKeys.plan, plan); invalidate(); client.invalidateQueries({ queryKey: plannerKeys.profile }) },
  })
}

/** "Leave them out": stop asking about what doesn't fit (until that changes). */
export function useFitSeen() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: () => api<PlanDetail>('/plans/current/fit/seen', { method: 'POST' }), onSuccess: invalidate })
}

/** Drop every missed task the catch-up card shows: their work stops coming back. */
export function useDropMissed() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: () => api<PlanDetail>('/plans/current/catch-up/drop', { method: 'POST' }), onSuccess: invalidate })
}

/** Drop one task's work from the plan. */
export function useDropTask() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: (id: string) => api<PlanDetail>(`/tasks/${id}/drop`, { method: 'POST' }), onSuccess: invalidate })
}

export function useUpdateTask() {
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: PlanTask['status'] }) =>
      api<PlanTask>(`/tasks/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: invalidate,
    onError: invalidate,   // e.g. the plan was just rebuilt: reload so the list shows the current tasks
  })
}

export function useMoveTask() {
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: ({ id, date }: { id: string; date: string }) =>
      api<PlanTask>(`/tasks/${id}/move`, { method: 'POST', body: JSON.stringify({ date }) }),
    onSuccess: invalidate,
  })
}

export function useReplan() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: () => api<PlanDetail>('/plans/current/replan', { method: 'POST' }), onSuccess: invalidate })
}

export function useCheckin() {
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: (body: CheckinRequest) => api<PlanDetail>('/plans/current/checkins', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: invalidate,
  })
}

/** "I can't study today": today's open tasks move to the coming days. */
export function useDayOff() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: () => api<PlanDetail>('/plans/current/day-off', { method: 'POST' }), onSuccess: invalidate })
}

/** Hide the "you missed ..." card until something else is missed. */
export function useCatchUpSeen() {
  const invalidate = useInvalidatePlanner()
  return useMutation({ mutationFn: () => api<PlanDetail>('/plans/current/catch-up/seen', { method: 'POST' }), onSuccess: invalidate })
}

/** Upcoming breaks (exams, travel): replaces the plan's breaks and re-plans around them. */
export function useSetBreaks() {
  const invalidate = useInvalidatePlanner()
  const client = useQueryClient()
  return useMutation({
    mutationFn: (busy: { start: string; end: string; label?: string | null }[]) =>
      api<PlanDetail>('/plans/current/busy', { method: 'PUT', body: JSON.stringify({ busy }) }),
    onSuccess: (plan) => { client.setQueryData(plannerKeys.plan, plan); invalidate(); client.invalidateQueries({ queryKey: plannerKeys.profile }) },
  })
}

/** The one-tap rating after ticking a task: how long it really took and how it felt. The plan learns your pace. */
export function useTaskFeedback() {
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: ({ id, ...body }: TaskFeedback & { id: string }) =>
      api<PlanTask>(`/tasks/${id}/feedback`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: invalidate,
  })
}

/** Plan changes that replace the plan in the cache straight away (the response is the new plan). */
function usePlanChange<T>(request: (arg: T) => Promise<PlanDetail>) {
  const client = useQueryClient()
  const invalidate = useInvalidatePlanner()
  return useMutation({
    mutationFn: request,
    onSuccess: (plan) => { client.setQueryData(plannerKeys.plan, plan); seedWeek(client, plan); invalidate() },
  })
}

/** Catch-up week on (no new topics for 7 days; reviews and started topics first) or off / "not now". */
export function useCatchUpMode() {
  return usePlanChange((on: boolean) =>
    api<PlanDetail>('/plans/current/catch-up-mode', { method: 'POST', body: JSON.stringify({ on }) }))
}

/** Hide the "your plan changed" card until the next change. */
export function useChangesSeen() {
  return usePlanChange(() => api<PlanDetail>('/plans/current/changes/seen', { method: 'POST' }))
}

/** Remove a topic from the plan for good (coach button). */
export function useDropTopic() {
  return usePlanChange((topicId: string) =>
    api<PlanDetail>(`/plans/current/topics/${encodeURIComponent(topicId)}/drop`, { method: 'POST' }))
}

/** Must / should / nice for one topic (coach button). */
export function useTopicPriority() {
  return usePlanChange(({ topicId, priority }: { topicId: string; priority: 'must' | 'should' | 'nice' }) =>
    api<PlanDetail>(`/plans/current/topics/${encodeURIComponent(topicId)}`, { method: 'PATCH', body: JSON.stringify({ priority }) }))
}

/** Your upcoming drives / OAs / interviews: the plan works back from each date. */
export function useSetDrives() {
  return usePlanChange((drives: Drive[]) =>
    api<PlanDetail>('/plans/current/drives', { method: 'PUT', body: JSON.stringify({ drives }) }))
}

/** The private calendar feed link (and reminder time). */
export function useCalendarLink(enabled: boolean) {
  return useQuery({ queryKey: ['calendar-link'], queryFn: () => api<CalendarLink>('/planner/calendar'), enabled, staleTime: 60_000 })
}

export function useCalendarSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (change: { reminder_time?: string; reset?: boolean }) => change.reset
      ? api<CalendarLink>('/planner/calendar/reset', { method: 'POST' })
      : api<CalendarLink>('/planner/calendar', { method: 'PUT', body: JSON.stringify({ reminder_time: change.reminder_time }) }),
    onSuccess: (link) => client.setQueryData(['calendar-link'], link),
  })
}
