'use client'

/** The coach conversation, used by the full page and the side panel. Suggestions are buttons; nothing runs until clicked. */
import { useQueryClient } from '@tanstack/react-query'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { Fragment, useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowUp, CalendarCheck, Check, Copy, FileText, Mic, MicOff, RotateCcw, Sparkles, Square, Trash2, Volume2, VolumeX } from 'lucide-react'

import { Button, Dialog, Spinner, buttonClass } from '@/components/ui'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCreateInterview } from '@/features/interview/hooks'
import { useSpeechInput } from '@/features/interview/useSpeechInput'
import { useAdjustPlan, useCatchUpMode, useDropTopic, useMoveTask, useReplan, useTopicPriority, useUpdateTask } from '@/features/planner/hooks'
import type { CoachAction, CoachMessage, DashboardOverview } from '@/lib/api/types'
import { endDemo } from '@/lib/demo'
import { cn } from '@/lib/utils'
import { useCoachMessages, useDeleteThread } from './hooks'
import { useCoach } from './CoachPanel'

const PAGES: Record<string, string> = {
  today: '/dashboard', planner: '/dashboard/planner', roadmap: '/dashboard/planner?tab=roadmap',
  progress: '/dashboard/planner?tab=progress', plan_setup: '/dashboard/planner/setup',
  interview: '/dashboard/interview', resume: '/dashboard/resume', settings: '/dashboard/settings',
}

/** Questions that fit the page you're on; on Today, the dashboard's own insights. */
function starters(page: string, dashboard: DashboardOverview | undefined): string[] {
  if (/^\/dashboard\/interview\/[^/]+$/.test(page)) {
    return ['Why did I lose marks in this interview?', 'Which topic from this interview should I study first?',
      'Is it in my plan already?']
  }
  if (page.startsWith('/dashboard/resume/analysis/')) {
    return ['What should I fix first here?', 'Which of these gaps matter most for this job?',
      'Should I add the missing skills to my study plan?']
  }
  if (page.startsWith('/dashboard/planner')) {
    return ['Is my plan realistic for my target date?', 'What should I focus on this week?', 'I missed yesterday. What now?']
  }
  const fromInsights = (dashboard?.insights ?? []).map((i) => i.ask)
  return [...fromInsights, 'What should I focus on this week?', 'How am I doing so far?',
    'Which topic should I practise in a mock interview?'].slice(0, 4)
}

const GROUPS = [
  { icon: CalendarCheck, title: 'Plan', items: ['Is my plan realistic for my target date?', 'I missed a few days. How do I catch up?'] },
  { icon: Mic, title: 'Interviews', items: ['Which topic should I practise in a mock interview?', 'Why are my interview scores low?'] },
  { icon: FileText, title: 'Resume', items: ['What should I fix first on my resume?', 'Which skills are missing for backend roles?'] },
]

const MAX_CHARS = 2000

export function CoachChat({ variant = 'page' }: { variant?: 'page' | 'panel' }) {
  const { demo } = useAuth()
  return demo ? <CoachLocked panel={variant === 'panel'} /> : <LiveCoachChat variant={variant} />
}

/** The demo account never calls the AI: the coach explains what it would do and how to get it. */
function CoachLocked({ panel }: { panel: boolean }) {
  return (
    <div className={cn('flex flex-col', panel ? 'min-h-0 flex-1 px-4 py-4' : '')} data-testid="coach-locked">
      <div className={cn('rounded-xl border border-border bg-surface', panel ? 'p-4' : 'p-6')}>
        <div className="flex items-start gap-3">
          <Avatar />
          <div>
            <p className="font-medium">The coach is switched off in the demo.</p>
            <p className="mt-1 text-sm text-fg-muted">
              With your own account, the coach sees your plan, today&apos;s tasks, resume review and interview scores, and
              answers from them. You can type or speak, have replies read aloud, and act on its suggestions with one click.
            </p>
          </div>
        </div>
        <p className="mb-2 mt-5 text-sm font-medium text-fg-muted">Students usually ask things like</p>
        <ul className="space-y-1.5 text-sm">
          {['What should I focus on this week?', 'I missed two days. How do I catch up?', 'Which topic should I practise in a mock interview?']
            .map((q) => <li key={q} className="rounded-lg bg-subtle/60 px-3 py-2 text-fg-muted">{q}</li>)}
        </ul>
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Link href="/auth/signup" onClick={() => endDemo()} className={buttonClass('primary', 'md')} data-testid="coach-locked-signup">
            Sign up to use the coach
          </Link>
          <Link href="/auth/login" onClick={() => endDemo()} className="text-sm font-medium text-fg-muted hover:text-fg">
            I already have an account
          </Link>
        </div>
      </div>
    </div>
  )
}

function LiveCoachChat({ variant = 'page' }: { variant?: 'page' | 'panel' }) {
  const { send, sendMessage, page, thread, setThread, speaker } = useCoach()
  const messages = useCoachMessages(thread)
  const remove = useDeleteThread()
  const dashboard = useQueryClient().getQueryData<DashboardOverview>(['dashboard'])
  const [text, setText] = useState('')
  const [lastSent, setLastSent] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const list = messages.data ?? []
  const loading = thread === undefined || messages.isLoading
  const onVoiceText = useCallback((t: string) => setText(t), [])
  const mic = useSpeechInput(onVoiceText)

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })   // returns a Promise in newer browsers: don't return it
  }, [list.length, send.isPending])

  // The box grows with the text, up to about 8 lines.
  useEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])

  const submit = (content: string) => {
    const value = content.trim()
    if (!value || send.isPending) return
    mic.stop()
    setLastSent(value)
    sendMessage(value, { onError: () => setText((current) => current || value) })   // keep what you typed
    setText('')
  }
  const toggleMic = () => {
    if (mic.listening) return mic.stop()
    speaker.stop()             // the mic would otherwise hear the coach's voice
    mic.start(text)
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit(text)
    }
  }
  const panel = variant === 'panel'
  const asked = new Set(list.filter((m) => m.role === 'user').map((m) => m.content))
  const followUps = starters(page, dashboard).filter((q) => !asked.has(q)).slice(0, 3)
  const lastIsReply = list.at(-1)?.role === 'assistant'

  return (
    <div className={cn('flex flex-col', panel ? 'min-h-0 flex-1' : 'min-h-[calc(100vh-12rem)]')}>
      <div className={cn('space-y-6', panel ? 'flex-1 overflow-y-auto px-4 py-4' : 'flex-1 pb-6')} aria-live="polite">
        {loading && <Spinner label="Loading…" />}
        {!loading && list.length === 0 && (
          <div className={cn('rounded-xl border border-border bg-surface', panel ? 'p-4' : 'p-6')}>
            <div className="flex items-start gap-3">
              <Avatar />
              <div>
                <p className="font-medium">Hi! I&apos;m your placement coach.</p>
                <p className="mt-1 text-sm text-fg-muted">I can see your plan, today&apos;s tasks, resume review, interview scores, gaps and the
                  page you have open. When I suggest something, it&apos;s a button: nothing happens until you click it.</p>
              </div>
            </div>
            <p className="mb-2 mt-5 text-xs font-medium uppercase tracking-wide text-fg-subtle">For this page</p>
            <div className="flex flex-wrap gap-2">
              {starters(page, dashboard).map((q) => <Chip key={q} onClick={() => submit(q)} testid="coach-starter">{q}</Chip>)}
            </div>
            <div className={cn('mt-5 grid gap-3', !panel && 'sm:grid-cols-3')}>
              {GROUPS.map(({ icon: Icon, title, items }) => (
                <div key={title} className="rounded-lg bg-subtle/60 p-3">
                  <p className="flex items-center gap-1.5 text-xs font-medium text-fg-muted"><Icon className="h-3.5 w-3.5" aria-hidden /> {title}</p>
                  <ul className="mt-1.5 space-y-1">
                    {items.map((q) => (
                      <li key={q}><button type="button" onClick={() => submit(q)} className="text-left text-sm hover:text-primary">{q}</button></li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        )}
        {list.map((m) => <Message key={m.id} message={m} />)}
        {send.isPending && <Typing />}
        {send.error && (
          <div className="flex items-start gap-3" role="alert">
            <Avatar />
            <div className="rounded-lg border border-danger/30 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">
              <p>{send.error.message}</p>
              <button type="button" onClick={() => { setText(''); submit(lastSent) }} className="mt-1.5 inline-flex items-center gap-1 font-medium underline-offset-2 hover:underline">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Try again
              </button>
            </div>
          </div>
        )}
        {lastIsReply && !send.isPending && followUps.length > 0 && (
          <div className="flex flex-wrap gap-2 pl-11" data-testid="coach-followups">
            {followUps.map((q) => <Chip key={q} onClick={() => submit(q)}>{q}</Chip>)}
          </div>
        )}
        <div ref={end} />
      </div>

      <form onSubmit={(e: FormEvent) => { e.preventDefault(); submit(text) }}
        className={cn('border-t border-border bg-bg pb-2 pt-3', panel ? 'px-4' : 'sticky bottom-0 -mx-1 px-1')}>
        <div className="relative rounded-xl border border-border bg-surface shadow-xs transition-colors focus-within:border-primary/60">
          <textarea ref={box} rows={1} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} maxLength={MAX_CHARS}
            placeholder={mic.listening ? 'Listening… speak now' : 'Ask about your plan, scores or this page…'} aria-label="Message" data-testid="coach-input"
            className={cn('block max-h-[200px] min-h-[48px] w-full resize-none rounded-xl bg-transparent px-3.5 py-3 text-sm outline-none placeholder:text-fg-subtle focus-visible:ring-0',
              mic.supported ? 'pr-[5.5rem]' : 'pr-12')} />
          <div className="absolute bottom-2 right-2 flex items-center gap-1">
            {mic.supported && (
              <button type="button" onClick={toggleMic} aria-pressed={mic.listening} data-testid="coach-mic"
                aria-label={mic.listening ? 'Stop listening' : 'Speak your question'} title={mic.listening ? 'Stop listening' : 'Speak'}
                className={cn('grid h-8 w-8 place-items-center rounded-lg transition-colors',
                  mic.listening ? 'bg-danger text-white' : 'text-fg-muted hover:bg-subtle hover:text-fg')}>
                {mic.listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
            )}
            <Button type="submit" size="sm" className="h-8 w-8 rounded-lg p-0" disabled={!text.trim() || send.isPending} aria-label="Send">
              <ArrowUp className="h-4 w-4" />
            </Button>
          </div>
        </div>
        <div className="mt-1.5 flex items-center justify-between gap-3 text-xs text-fg-subtle">
          <span className="hidden sm:inline"><kbd className="font-sans">Enter</kbd> to send · <kbd className="font-sans">Shift + Enter</kbd> for a new line</span>
          <span className="ml-auto flex items-center gap-3">
            {text.length > MAX_CHARS * 0.8 && <span className="tabular">{text.length} / {MAX_CHARS}</span>}
            {speaker.supported && (
              <button type="button" onClick={() => speaker.setEnabled(!speaker.enabled)} aria-pressed={speaker.enabled} data-testid="coach-speaker"
                className={cn('inline-flex items-center gap-1 hover:text-fg', speaker.enabled && 'text-primary')}>
                {speaker.enabled ? <Volume2 className="h-3 w-3" aria-hidden /> : <VolumeX className="h-3 w-3" aria-hidden />}
                {speaker.enabled ? 'Reading replies aloud' : 'Read replies aloud'}
              </button>
            )}
            {thread && list.length > 0 && (
              <button type="button" onClick={() => confirm('Delete this conversation?') && remove.mutate(thread, { onSuccess: () => setThread(null) })}
                className="inline-flex items-center gap-1 hover:text-fg">
                <Trash2 className="h-3 w-3" aria-hidden /> Delete chat
              </button>
            )}
          </span>
        </div>
      </form>
    </div>
  )
}

function Avatar() {
  return (
    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary-soft text-primary" aria-hidden>
      <Sparkles className="h-4 w-4" />
    </span>
  )
}

function Chip({ children, onClick, testid }: { children: ReactNode; onClick: () => void; testid?: string }) {
  return (
    <button type="button" onClick={onClick} data-testid={testid}
      className="rounded-full border border-border bg-surface px-3 py-1.5 text-left text-sm text-fg-muted transition-colors hover:border-primary/50 hover:text-fg">
      {children}
    </button>
  )
}

function Typing() {
  return (
    <div className="flex items-center gap-3" role="status">
      <Avatar />
      <div className="flex items-center gap-2 rounded-lg bg-subtle px-3.5 py-2.5 text-sm text-fg-muted">
        <span className="flex gap-1" aria-hidden>
          {[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 animate-dot rounded-full bg-fg-subtle" style={{ animationDelay: `${i * 0.16}s` }} />)}
        </span>
        Looking at your plan, scores and this page…
      </div>
    </div>
  )
}

function time(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
}

/** "**bold**" inside a line. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) return <code key={i} className="rounded bg-subtle px-1 py-0.5 font-mono text-[0.85em]">{part.slice(1, -1)}</code>
    return <Fragment key={i}>{part}</Fragment>
  })
}

/** The coach's small markdown: paragraphs, "- " and "1. " lists, "### " headings, **bold** and `code`. Rendered as React
 * text, never HTML. */
export function RichText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let items: string[] = []
  let ordered = false
  const flush = () => {
    if (!items.length) return
    const List = ordered ? 'ol' : 'ul'
    blocks.push(<List key={blocks.length} className={cn('space-y-1 pl-5', ordered ? 'list-decimal' : 'list-disc')}>
      {items.map((b, i) => <li key={i} className="pl-0.5">{inline(b)}</li>)}</List>)
    items = []
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const bullet = line.match(/^[-*•]\s+(.*)$/)
    const number = line.match(/^\d+[.)]\s+(.*)$/)
    if (bullet || number) {
      if (items.length && ordered !== Boolean(number)) flush()
      ordered = Boolean(number)
      items.push((bullet ?? number)![1])
      continue
    }
    flush()
    const heading = line.match(/^#{1,4}\s+(.*)$/)
    if (heading) blocks.push(<p key={blocks.length} className="pt-1 font-semibold">{inline(heading[1])}</p>)
    else if (line) blocks.push(<p key={blocks.length}>{inline(line)}</p>)
  }
  flush()
  return <div className="space-y-2">{blocks}</div>
}

function Message({ message }: { message: CoachMessage }) {
  const [copied, setCopied] = useState(false)
  const { speaker } = useCoach()
  if (message.role === 'user') {
    return (
      <div className="group flex flex-col items-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-sm text-primary-fg">{message.content}</p>
        <span className="mt-1 text-[11px] text-fg-subtle opacity-0 transition-opacity group-hover:opacity-100">{time(message.created_at)}</span>
      </div>
    )
  }
  const copy = () => { navigator.clipboard?.writeText(message.content); setCopied(true); setTimeout(() => setCopied(false), 1500) }
  return (
    <div className="group flex items-start gap-3" data-testid="coach-reply">
      <Avatar />
      <div className="min-w-0 max-w-[92%] flex-1">
        <div className="rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-3 text-sm leading-relaxed shadow-xs">
          <RichText text={message.content} />
        </div>
        {!!message.actions?.length && (
          <div className="mt-2.5 flex flex-wrap gap-2">{message.actions.map((a, i) => <ActionButton key={i} action={a} />)}</div>
        )}
        <div className="mt-1 flex items-center gap-2 text-[11px] text-fg-subtle">
          <span>Coach · {time(message.created_at)}</span>
          <button type="button" onClick={copy} className="inline-flex items-center gap-1 opacity-0 transition-opacity hover:text-fg focus:opacity-100 group-hover:opacity-100" aria-label="Copy reply">
            {copied ? <Check className="h-3 w-3 text-success" aria-hidden /> : <Copy className="h-3 w-3" aria-hidden />} {copied ? 'Copied' : 'Copy'}
          </button>
          {speaker.supported && (
            speaker.speaking === message.id
              ? <button type="button" onClick={speaker.stop} className="inline-flex items-center gap-1 text-primary hover:text-fg" aria-label="Stop reading">
                  <Square className="h-3 w-3" aria-hidden /> Stop
                </button>
              : <button type="button" onClick={() => speaker.speak(message.content, message.id)} aria-label="Read reply aloud"
                  className="inline-flex items-center gap-1 opacity-0 transition-opacity hover:text-fg focus:opacity-100 group-hover:opacity-100">
                  <Volume2 className="h-3 w-3" aria-hidden /> Listen
                </button>
          )}
        </div>
      </div>
    </div>
  )
}

const PLAN_EDITS = new Set(['set_hours', 'set_target_date', 'drop_topic', 'set_topic_priority', 'catch_up_week'])

/** Runs a proposed action through the normal API, only when clicked. Plan changes show a preview first. */
function ActionButton({ action }: { action: CoachAction }) {
  const router = useRouter()
  const { setOpen } = useCoach()
  const update = useUpdateTask()
  const move = useMoveTask()
  const replan = useReplan()
  const interview = useCreateInterview()
  const adjust = useAdjustPlan()
  const dropTopic = useDropTopic()
  const priority = useTopicPriority()
  const catchUp = useCatchUpMode()
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const busy = update.isPending || move.isPending || replan.isPending || interview.isPending || adjust.isPending
    || dropTopic.isPending || priority.isPending || catchUp.isPending

  const run = () => {
    const ok = () => { setDone(true); setConfirming(false) }
    const fail = (e: Error) => { setError(e.message); setConfirming(false) }
    switch (action.type) {
      case 'open_page':
        setOpen(false)
        return router.push(PAGES[action.page ?? 'today'] ?? '/dashboard')
      case 'mark_task_done': return update.mutate({ id: action.task_id!, status: 'done' }, { onSuccess: ok, onError: fail })
      case 'move_task': return move.mutate({ id: action.task_id!, date: action.date! }, { onSuccess: ok, onError: fail })
      case 'replan': return replan.mutate(undefined, { onSuccess: ok, onError: fail })
      case 'set_hours': return adjust.mutate({ add_minutes_per_day: action.minutes! }, { onSuccess: ok, onError: fail })
      case 'set_target_date': return adjust.mutate({ target_date: action.date! }, { onSuccess: ok, onError: fail })
      case 'drop_topic': return dropTopic.mutate(action.topic_id!, { onSuccess: ok, onError: fail })
      case 'set_topic_priority':
        return priority.mutate({ topicId: action.topic_id!, priority: action.priority! }, { onSuccess: ok, onError: fail })
      case 'catch_up_week': return catchUp.mutate(true, { onSuccess: ok, onError: fail })
      case 'start_interview':
        return interview.mutate({ track: action.track ?? 'fundamentals', mode: 'practice', question_count: 5, difficulty: 'any',
          topics: action.topics?.length ? action.topics : ['os', 'dbms', 'cn', 'oop'] },
        { onSuccess: (data) => { setOpen(false); router.push(`/dashboard/interview/${data.id}`) }, onError: fail })
    }
  }
  const edit = PLAN_EDITS.has(action.type)
  return (
    <span className="inline-flex flex-col">
      <Button variant="secondary" size="sm" onClick={() => (edit ? setConfirming(true) : run())} loading={busy && !confirming}
        disabled={done} data-testid="coach-action" className={cn(done && 'text-success')}>
        {done && <Check className="h-3.5 w-3.5" />} {action.label}
      </Button>
      {error && <span className="mt-1 text-xs text-danger">{error}</span>}
      {confirming && (
        <Dialog open onClose={() => setConfirming(false)} title="Change your plan?" description={action.label}
          footer={<>
            <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
            <Button loading={busy} onClick={run} data-testid="coach-action-apply">Apply</Button>
          </>}>
          <p className="text-sm text-fg-muted" data-testid="coach-action-preview">{action.preview ?? 'Your plan will be updated and the coming days re-planned.'}</p>
        </Dialog>
      )}
    </span>
  )
}
