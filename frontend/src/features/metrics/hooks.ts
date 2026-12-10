import { useQuery } from '@tanstack/react-query'

import { api } from '@/lib/api/client'
import type { Me, MetricsReport } from '@/lib/api/types'

/** Whether the signed-in user may see the admin metrics (emails in the backend's ADMIN_EMAILS). */
export function useMe() {
  return useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me'), staleTime: 10 * 60_000, retry: false })
}

export function useMetrics(days: number, enabled: boolean) {
  return useQuery({ queryKey: ['admin-metrics', days], queryFn: () => api<MetricsReport>(`/admin/metrics?days=${days}`), enabled, staleTime: 60_000 })
}
