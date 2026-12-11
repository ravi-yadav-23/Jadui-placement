/** Coach chat + dashboard queries. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useAuth } from '@/features/auth/AuthProvider'
import { api } from '@/lib/api/client'
import type { CoachMessage, CoachThread, DashboardOverview } from '@/lib/api/types'
import { readSnapshot, writeSnapshot } from '@/lib/snapshot'

/** Opens instantly with the copy from the last visit (`isPlaceholderData`) while the fresh one loads. */
export function useDashboard() {
  const { user } = useAuth()
  return useQuery({
    queryKey: ['dashboard'],
    placeholderData: () => readSnapshot<DashboardOverview>(user?.id, 'dashboard'),
    queryFn: async () => {
      const data = await api<DashboardOverview>('/dashboard')
      writeSnapshot(user?.id, 'dashboard', data)
      return data
    },
  })
}

export const coachKeys = {
  threads: ['coach-threads'] as const,
  /** `null` = a new chat that has no messages yet. */
  messages: (thread: string | null) => ['coach', thread ?? 'new'] as const,
}

/** Past conversations, most recent first. */
export function useCoachThreads(enabled = true) {
  return useQuery({ queryKey: coachKeys.threads, queryFn: () => api<CoachThread[]>('/coach/threads'), enabled })
}

/** One conversation. `undefined` = not decided yet (still loading the list); `null` = a new, empty chat. */
export function useCoachMessages(thread: string | null | undefined) {
  return useQuery({
    queryKey: coachKeys.messages(thread ?? null),
    queryFn: () => (thread ? api<CoachMessage[]>(`/coach/messages?thread_id=${encodeURIComponent(thread)}`) : Promise.resolve([])),
    enabled: thread !== undefined,
  })
}

type SendVars = { content: string; page?: string; thread_id?: string | null }

/** `page` is the path the student has open, so the coach can answer "why is this low?" about that page.
 * Without a thread_id the server starts a new conversation; the reply says which one it is. */
export function useSendMessage() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ content, page, thread_id }: SendVars) =>
      api<CoachMessage>('/coach/messages', { method: 'POST', body: JSON.stringify({ content, page, thread_id: thread_id || undefined }) }),
    // Show the question immediately; the server stores it together with the reply.
    onMutate: ({ content, thread_id }) => {
      const key = coachKeys.messages(thread_id ?? null)
      const previous = client.getQueryData<CoachMessage[]>(key) ?? []
      const pending: CoachMessage = {
        id: 'pending', role: 'user', content, actions: [], created_at: new Date().toISOString(), thread_id: thread_id ?? 'new',
      }
      client.setQueryData(key, [...previous, pending])
      return { previous, key }
    },
    onError: (_error, _vars, context) => { if (context) client.setQueryData(context.key, context.previous) },
    onSuccess: (reply, vars, context) => {
      // Move the conversation (with the question) under its real thread id, then refresh it from the server.
      const shown = (context ? client.getQueryData<CoachMessage[]>(context.key) : undefined) ?? []
      const question = shown.find((m) => m.id === 'pending')
      const kept = shown.filter((m) => m.id !== 'pending')
      client.setQueryData(coachKeys.messages(reply.thread_id),
        [...kept, ...(question ? [{ ...question, id: `local-${reply.id}`, thread_id: reply.thread_id }] : []), reply])
      if (!vars.thread_id) client.setQueryData(coachKeys.messages(null), [])
      client.invalidateQueries({ queryKey: coachKeys.messages(reply.thread_id) })
      client.invalidateQueries({ queryKey: coachKeys.threads })
    },
  })
}

export function useDeleteThread() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (thread: string) => api<void>(`/coach/threads/${encodeURIComponent(thread)}`, { method: 'DELETE' }),
    onSuccess: (_data, thread) => {
      client.removeQueries({ queryKey: coachKeys.messages(thread) })
      client.invalidateQueries({ queryKey: coachKeys.threads })
    },
  })
}

/** Deletes every conversation (Settings). */
export function useClearCoach() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api<void>('/coach/messages', { method: 'DELETE' }),
    onSuccess: () => {
      client.removeQueries({ queryKey: ['coach'] })
      client.setQueryData(coachKeys.threads, [])
    },
  })
}
