'use client'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'

import { BackendStatus } from '@/components/shell/BackendStatus'
import { WebVitals } from '@/components/shell/WebVitals'
import { AuthProvider } from '@/features/auth/AuthProvider'
import { ApiError } from '@/lib/api/client'

/** Retry only what can succeed later (no connection, busy or restarting server), never a 4xx. */
function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError) return error.retryable && failureCount < 3
  return failureCount < 1
}

/** React Query (fetching, caching, polling) + the signed-in user, for every page. */
export default function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({
      defaultOptions: {
        queries: {
          retry: shouldRetry,
          retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
          refetchOnWindowFocus: false,
          staleTime: 15_000,
        },
      },
    }),
  )
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>{children}</AuthProvider>
      <BackendStatus />
      <WebVitals />
    </QueryClientProvider>
  )
}
