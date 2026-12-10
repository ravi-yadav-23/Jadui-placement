/** Coach chat + dashboard queries. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useAuth } from '@/features/auth/AuthProvider'
import { api } from '@/lib/api/client'
import type { CoachMessage, DashboardOverview } from '@/lib/api/types'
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

export function useCoachMessages() {
  return useQuery({ queryKey: ['coach'], queryFn: () => api<CoachMessage[]>('/coach/messages') })
}

/** `page` is the path the student has open, so the coach can answer "why is this low?" about that page. */
export function useSendMessage() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ content, page }: { content: string; page?: string }) =>
      api<CoachMessage>('/coach/messages', { method: 'POST', body: JSON.stringify({ content, page }) }),
    // Show the question immediately; the server stores it together with the reply.
    onMutate: ({ content }) => {
      const previous = client.getQueryData<CoachMessage[]>(['coach']) ?? []
      const pending: CoachMessage = { id: 'pending', role: 'user', content, actions: [], created_at: new Date().toISOString() }
      client.setQueryData(['coach'], [...previous, pending])
      return { previous }
    },
    onError: (_error, _content, context) => client.setQueryData(['coach'], context?.previous ?? []),
    onSettled: () => client.invalidateQueries({ queryKey: ['coach'] }),
  })
}

export function useClearCoach() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api<void>('/coach/messages', { method: 'DELETE' }),
    onSuccess: () => client.setQueryData(['coach'], []),
  })
}
