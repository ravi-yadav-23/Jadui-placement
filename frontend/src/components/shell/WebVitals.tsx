'use client'

import { useReportWebVitals } from 'next/web-vitals'
import { useEffect } from 'react'

import { BASE_URL } from '@/lib/api/client'
import { E2E_TOKEN } from '@/lib/supabase'

/**
 * Real-user page speed: Core Web Vitals (LCP, INP, CLS, FCP, TTFB) from this browser, sent to the backend when the
 * tab is hidden or closed, in one beacon. Anonymous: the page template (ids replaced by [id]) and the value only.
 * The admin metrics page turns them into p75 numbers.
 */
const WANTED = new Set(['LCP', 'INP', 'CLS', 'FCP', 'TTFB'])
const queue: { name: string; value: number; page: string }[] = []

function pageTemplate(path: string) {
  return path.split('/').map((part) => (/[0-9a-f]{8}-|^\d+$|^[0-9a-f-]{20,}$/i.test(part) ? '[id]' : part)).join('/').slice(0, 120)
}

function flush() {
  if (!queue.length || E2E_TOKEN) return
  const body = JSON.stringify({ vitals: queue.splice(0, 20) })
  const url = `${BASE_URL}/api/v2/metrics/vitals`
  // text/plain keeps this a "simple" request: no CORS preflight, and it still goes out while the page unloads.
  const blob = new Blob([body], { type: 'text/plain' })
  if (!navigator.sendBeacon?.(url, blob)) fetch(url, { method: 'POST', body, keepalive: true, headers: { 'content-type': 'text/plain' } }).catch(() => {})
}

export function WebVitals() {
  useReportWebVitals((metric) => {
    if (WANTED.has(metric.name)) queue.push({ name: metric.name, value: Math.round(metric.value * 1000) / 1000, page: pageTemplate(window.location.pathname) })
  })
  useEffect(() => {
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', flush)
    return () => { document.removeEventListener('visibilitychange', onHide); window.removeEventListener('pagehide', flush) }
  }, [])
  return null
}
