/**
 * React Query hooks for the resume screener.
 *
 * Background jobs (upload processing, JD parsing, analyses) return immediately with a status;
 * the detail hooks poll every 1.5 s while the status is still queued/processing/running.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from '@/lib/api/client'
import { isDemo } from '@/lib/demo'
import type {
  AnalysisDetail,
  AnalysisMarks,
  AnalysisSummary,
  CreateAnalysis,
  JdDetail,
  JdSummary,
  ResumeDetail,
  ResumeProfile,
  ResumeSummary,
} from '@/lib/api/types'

const POLL_MS = 1500
const isPending = (status?: string) => status === 'queued' || status === 'processing' || status === 'running'

export const keys = {
  resumes: ['resumes'] as const,
  resume: (id: string) => ['resumes', id] as const,
  jds: ['jds'] as const,
  jd: (id: string) => ['jds', id] as const,
  analyses: (resumeId?: string) => ['analyses', { resumeId }] as const,
  analysis: (id: string) => ['analysis', id] as const,
}

// ---------- Resumes ----------

export function useResumes() {
  return useQuery({ queryKey: keys.resumes, queryFn: () => api<ResumeSummary[]>('/resumes') })
}

export function useResume(id: string) {
  return useQuery({
    queryKey: keys.resume(id),
    queryFn: () => api<ResumeDetail>(`/resumes/${id}`),
    refetchInterval: (query) => (isPending(query.state.data?.status) ? POLL_MS : false),
  })
}

export function useUploadResume() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ file, title }: { file: File; title?: string }) => {
      const form = new FormData()
      form.append('file', file)
      if (title) form.append('title', title)
      return api<ResumeSummary>('/resumes', { method: 'POST', body: form })
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.resumes }),
  })
}

export function useUpdateProfile(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (profile: ResumeProfile) =>
      api<ResumeDetail>(`/resumes/${id}/profile`, { method: 'PATCH', body: JSON.stringify(profile) }),
    onSuccess: (data) => client.setQueryData(keys.resume(id), data),
  })
}

export function useDeleteResume() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api<void>(`/resumes/${id}`, { method: 'DELETE' }),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.resumes }),
  })
}

export function useResumeFileUrl(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ['resume-file', id],
    queryFn: () => api<{ url: string }>(`/resumes/${id}/file`),
    enabled,
    staleTime: 4 * 60 * 1000, // signed URLs live 5 minutes
  })
}

// ---------- Job descriptions ----------

export function useJds() {
  return useQuery({ queryKey: keys.jds, queryFn: () => api<JdSummary[]>('/jds') })
}

export function useJd(id: string | null) {
  return useQuery({
    queryKey: keys.jd(id ?? ''),
    queryFn: () => api<JdDetail>(`/jds/${id}`),
    enabled: Boolean(id),
    refetchInterval: (query) => (isPending(query.state.data?.status) ? POLL_MS : false),
  })
}

export function useCreateJd() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { raw_text: string; title?: string; company?: string }) =>
      api<JdSummary>('/jds', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.jds }),
  })
}

// ---------- Analyses ----------

export function useAnalyses(resumeId?: string) {
  return useQuery({
    queryKey: keys.analyses(resumeId),
    queryFn: () => api<AnalysisSummary[]>(`/analyses${resumeId ? `?resume_id=${resumeId}` : ''}`),
  })
}

export function useAnalysis(id: string) {
  return useQuery({
    queryKey: keys.analysis(id),
    queryFn: () => api<AnalysisDetail>(`/analyses/${id}`),
    refetchInterval: (query) => (isPending(query.state.data?.status) ? POLL_MS : false),
  })
}

export function useCreateAnalysis() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: CreateAnalysis) => api<AnalysisSummary>('/analyses', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['analyses'] }),
  })
}

// ---------- Marks ("Mark fixed" / "Mark applied") ----------

const readLocal = (key: string): string[] => {
  try { return JSON.parse(localStorage.getItem(key) ?? '[]') as string[] } catch { return [] }
}
const writeLocal = (key: string, ids: string[]) => {
  try { ids.length ? localStorage.setItem(key, JSON.stringify(ids)) : localStorage.removeItem(key) } catch { /* storage blocked */ }
}

/**
 * Bullets the student has marked fixed (review) or applied (JD match). Saved on the analysis, so every device
 * shows the same progress. Falls back to this browser's storage when the server can't save marks yet
 * (`saved` is null), for the read-only demo, and for a mark made offline (sent up the next time the page opens).
 */
export function useMarks(analysisId: string, saved: string[] | null | undefined, localKey: string) {
  const client = useQueryClient()
  const synced = Array.isArray(saved) && !isDemo()
  const [local, setLocal] = useState(!synced)
  const [marked, setMarked] = useState<string[]>(saved ?? [])
  const [error, setError] = useState<string | null>(null)
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const pending = useRef(0)

  const store = useCallback((ids: string[]) => {
    client.setQueryData<AnalysisDetail>(keys.analysis(analysisId), (old) => (old ? { ...old, marked: ids } : old))
  }, [client, analysisId])

  // One request at a time, so two quick clicks can't overwrite each other on the server.
  const send = useCallback((id: string, done: boolean) => {
    pending.current += 1
    const run = queue.current.then(() => api<AnalysisMarks>(`/analyses/${analysisId}/marks/${encodeURIComponent(id)}`,
      { method: done ? 'PUT' : 'DELETE' }))
    queue.current = run.catch(() => undefined).finally(() => { pending.current -= 1 })
    return run.then((res) => { if (pending.current <= 1) { setMarked(res.marked); store(res.marked) } return res })
  }, [analysisId, store])

  // Local mode: read this browser's marks. Synced mode: send up marks kept here before syncing existed.
  useEffect(() => {
    const kept = readLocal(localKey)
    if (!synced) { setMarked(kept); setLocal(true); return }
    const missing = kept.filter((id) => !(saved ?? []).includes(id))
    if (!missing.length) { if (kept.length) writeLocal(localKey, []); return }
    setMarked((m) => Array.from(new Set([...m, ...missing])))
    Promise.all(missing.map((id) => send(id, true))).then(() => writeLocal(localKey, [])).catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId, localKey, synced])

  // Another device changed the marks (the page refetches on focus): show them, unless a change is on its way.
  useEffect(() => {
    if (synced && !local && pending.current === 0 && saved) setMarked(saved)
  }, [saved, synced, local])

  const toggle = (id: string) => {
    const done = !marked.includes(id)
    const next = done ? [...marked, id] : marked.filter((x) => x !== id)
    setMarked(next)
    setError(null)
    if (local) { writeLocal(localKey, next); return }
    send(id, done).catch((err: unknown) => {
      if (err instanceof ApiError && err.code === 'marks_unavailable') {
        setLocal(true); writeLocal(localKey, next); return
      }
      if (done) {
        writeLocal(localKey, Array.from(new Set([...readLocal(localKey), id])))
        setError("Couldn't save to your account, so it's kept in this browser. It syncs the next time you open this page.")
      } else {
        setMarked((m) => (m.includes(id) ? m : [...m, id]))
        setError(err instanceof Error ? `Couldn't undo: ${err.message}` : "Couldn't undo. Please try again.")
      }
    })
  }

  return { fixed: marked, toggle, error, synced: !local }
}
