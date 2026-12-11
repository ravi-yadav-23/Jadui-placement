'use client'

/**
 * A running interview as a conversation: every question and answer stays on screen, the interviewer can read each
 * question aloud, and you answer by voice or by typing. Answering moves straight on (the next question or a written
 * cross-question comes back at once); everything is scored together when the interview ends.
 */
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Flag, Lightbulb, Mic, MicOff, RotateCcw, Send, SkipForward, UserRound, Volume2, VolumeX } from 'lucide-react'

import { Button, Spinner } from '@/components/ui'
import type { InterviewDetail, TurnOut } from '@/lib/api/types'
import { useSpeaker } from '@/lib/speaker'
import { cn } from '@/lib/utils'
import { ErrorBox } from '@/features/resume/components/ui'
import { useAnswer, useFinish, useRetryScoring, useSkip } from '../hooks'
import { TRACKS } from '../labels'
import { useSpeechInput } from '../useSpeechInput'

const MAX_CHARS = 6000   // same limit as the backend (INTERVIEW_MAX_ANSWER_CHARS)
const AUTO_LISTEN_KEY = 'voice:interview-autolisten'

export default function InterviewChat({ interview }: { interview: InterviewDetail }) {
  const id = interview.id
  const answer = useAnswer(id)
  const skip = useSkip(id)
  const finish = useFinish(id)
  const retry = useRetryScoring(id)
  const speaker = useSpeaker('voice:interview', true)
  const [autoListen, setAutoListen] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => { setAutoListen(localStorage.getItem(AUTO_LISTEN_KEY) === '1') }, [])
  const toggleAutoListen = (on: boolean) => {
    setAutoListen(on)
    try { localStorage.setItem(AUTO_LISTEN_KEY, on ? '1' : '0') } catch { /* private mode */ }
  }

  const turns = interview.turns
  const current = turns.at(-1)
  const open = current?.status === 'asked' && !interview.scoring ? current : null
  const busy = answer.isPending || skip.isPending || finish.isPending
  const actionError = answer.error || skip.error || finish.error || retry.error

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length, interview.scoring?.state])

  // Question numbers for the transcript ("Question 3"), counted over main questions only.
  const numbers = new Map<string, number>()
  let n = 0
  for (const t of turns) if (t.kind === 'main') numbers.set(t.id, ++n)

  return (
    <div className="mx-auto max-w-3xl">
      <header className="sticky top-0 z-10 -mx-1 mb-4 space-y-2 border-b border-border bg-bg/95 px-1 pb-3 pt-1 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="font-medium">{TRACKS[interview.track].label}{interview.mode === 'practice' ? ' · practice' : ''}</span>
          <div className="flex items-center gap-1">
            <span className="tabular mr-2 text-fg-muted" data-testid="progress">Question {interview.question_number} of {interview.question_count}</span>
            {speaker.supported && (
              <button type="button" onClick={() => speaker.setEnabled(!speaker.enabled)} aria-pressed={speaker.enabled}
                title={speaker.enabled ? 'Interviewer voice on' : 'Interviewer voice off'} data-testid="speaker-toggle"
                className={cn('rounded-md border p-1.5', speaker.enabled ? 'border-primary text-primary' : 'border-border text-fg-subtle hover:text-fg')}>
                {speaker.enabled ? <Volume2 className="h-4 w-4" aria-hidden /> : <VolumeX className="h-4 w-4" aria-hidden />}
                <span className="sr-only">Read questions aloud</span>
              </button>
            )}
            {!interview.scoring && (
              <button type="button" disabled={busy} data-testid="finish-interview"
                onClick={() => confirm('End the interview now? Your answers so far are scored; unanswered questions are left out.') && finish.mutate(undefined)}
                className="ml-1 flex items-center gap-1 rounded-md px-2 py-1.5 text-fg-muted hover:bg-subtle hover:text-danger disabled:opacity-40">
                <Flag className="h-4 w-4" aria-hidden /> End
              </button>
            )}
          </div>
        </div>
        <div className="h-1 rounded-full bg-subtle">
          <div className="h-1 rounded-full bg-primary transition-all"
            style={{ width: `${(100 * Math.max(0, interview.question_number - (open ? 1 : 0))) / Math.max(1, interview.question_count)}%` }} />
        </div>
      </header>

      <ol className="space-y-5 pb-4" aria-live="polite">
        {turns.map((turn) => (
          <li key={turn.id} className="space-y-3">
            <InterviewerBubble turn={turn} number={numbers.get(turn.id)} current={turn === open}
              onReplay={speaker.supported ? () => speaker.speak(turn.question, turn.id) : undefined}
              speaking={speaker.speaking === turn.id} />
            {turn.status !== 'asked' && <AnswerBubble turn={turn} />}
            {turn.key_points && turn.key_points.length > 0 && <KeyPoints points={turn.key_points} />}
          </li>
        ))}
      </ol>

      {open && (
        <Composer key={open.id} turn={open} busy={busy} speaker={speaker} autoListen={autoListen}
          onAutoListen={toggleAutoListen}
          onSkip={() => skip.mutate(undefined)}
          onSubmit={(body) => answer.mutate({ turnId: open.id, body })} />
      )}

      {interview.scoring?.state === 'running' && (
        <div className="card-base flex items-center gap-3" data-testid="scoring">
          <Spinner label={`Scoring your ${interview.scoring.answers} answer${interview.scoring.answers === 1 ? '' : 's'}… this usually takes under a minute.`} />
        </div>
      )}
      {interview.scoring?.state === 'failed' && (
        <div className="card-base space-y-3">
          <ErrorBox error={new Error(interview.scoring.error || 'Could not score your answers.')} />
          <p className="text-sm text-fg-muted">Your answers are saved. Try again in a moment.</p>
          <Button onClick={() => retry.mutate(undefined)} loading={retry.isPending} data-testid="retry-scoring">
            <RotateCcw className="h-4 w-4" /> Score my answers
          </Button>
        </div>
      )}
      {actionError && <div className="mt-3"><ErrorBox error={actionError} /></div>}
      <div ref={end} />
    </div>
  )
}

function InterviewerBubble({ turn, number, current, onReplay, speaking }: {
  turn: TurnOut; number?: number; current: boolean; onReplay?: () => void; speaking: boolean
}) {
  return (
    <div className="flex items-start gap-3">
      <span className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-full',
        current ? 'bg-primary text-primary-fg' : 'bg-subtle text-fg-muted')} aria-hidden>
        <UserRound className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <p className={cn('mb-1 text-xs font-medium', turn.kind === 'follow_up' ? 'text-primary' : 'text-fg-subtle')}>
          {turn.kind === 'follow_up' ? 'Follow-up question' : `Question ${number ?? ''}`}
        </p>
        <div className={cn('rounded-2xl rounded-tl-md border px-4 py-3',
          current ? 'border-primary/40 bg-surface shadow-xs' : 'border-border bg-surface')}>
          <p className={cn('leading-relaxed', current ? 'text-md font-medium' : 'text-sm')} data-testid={current ? 'question' : undefined}>
            {turn.question}
          </p>
        </div>
        {onReplay && (
          <button type="button" onClick={onReplay} className="mt-1 inline-flex items-center gap-1 text-xs text-fg-subtle hover:text-fg">
            <Volume2 className={cn('h-3 w-3', speaking && 'text-primary')} aria-hidden /> {speaking ? 'Reading…' : 'Listen'}
          </button>
        )}
      </div>
    </div>
  )
}

function AnswerBubble({ turn }: { turn: TurnOut }) {
  if (turn.status === 'skipped') {
    return <p className="pr-1 text-right text-sm italic text-fg-subtle">Skipped</p>
  }
  const words = turn.answer?.trim() ? turn.answer.trim().split(/\s+/).length : 0
  return (
    <div className="flex flex-col items-end">
      <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary-soft px-4 py-3 text-sm text-fg">{turn.answer}</p>
      <span className="mt-1 text-[11px] text-fg-subtle">{turn.answer_mode === 'voice' ? 'Spoken' : 'Typed'} · {words} words</span>
    </div>
  )
}

function KeyPoints({ points }: { points: string[] }) {
  return (
    <details className="ml-11 rounded-lg border border-border bg-subtle/50 px-3 py-2 text-sm" data-testid="key-points">
      <summary className="flex cursor-pointer select-none items-center gap-1.5 text-fg-muted">
        <Lightbulb className="h-3.5 w-3.5 text-warning" aria-hidden /> A strong answer covers
      </summary>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-fg">
        {points.map((p) => <li key={p}>{p}</li>)}
      </ul>
    </details>
  )
}

type Speaker = ReturnType<typeof useSpeaker>

/** The answer box for the open question. Voice fills the same text box, so you can fix it before sending. */
function Composer({ turn, busy, speaker, autoListen, onAutoListen, onSkip, onSubmit }: {
  turn: TurnOut
  busy: boolean
  speaker: Speaker
  autoListen: boolean
  onAutoListen: (on: boolean) => void
  onSkip: () => void
  onSubmit: (body: { answer: string; answer_mode: 'text' | 'voice'; duration_seconds: number }) => void
}) {
  const [text, setText] = useState('')
  const [usedVoice, setUsedVoice] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const box = useRef<HTMLTextAreaElement>(null)
  const onVoiceText = useCallback((t: string) => setText(t), [])
  const mic = useSpeechInput(onVoiceText)
  const { start: startMic, stop: stopMic } = mic

  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => { clearInterval(timer); stopMic() }
  }, [stopMic])

  // Read the new question aloud; with auto-listen, open the mic when the interviewer finishes speaking.
  const { enabled: speakOn, speak, stop: stopSpeaking } = speaker
  useEffect(() => {
    if (!speakOn) return
    speak(turn.question, turn.id, () => {
      if (autoListen) { setUsedVoice(true); startMic('') }
    })
    // Only when the question changes (this component is keyed by turn id), not when a setting toggles.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 96), 280)}px`
  }, [text])

  const toggleMic = () => {
    if (mic.listening) return stopMic()
    stopSpeaking()              // the mic would otherwise hear the interviewer's voice
    setUsedVoice(true)
    startMic(text)
  }
  const submit = () => {
    if (!text.trim() || busy) return
    stopMic()
    stopSpeaking()
    onSubmit({ answer: text.trim(), answer_mode: usedVoice ? 'voice' : 'text', duration_seconds: usedVoice ? mic.spokenSeconds() : seconds })
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit() }
  }
  const words = text.trim() ? text.trim().split(/\s+/).length : 0

  return (
    <div className="sticky bottom-0 -mx-1 border-t border-border bg-bg/95 px-1 pb-3 pt-3 backdrop-blur">
      <div className="rounded-xl border border-border bg-surface shadow-xs focus-within:border-primary/60">
        <textarea ref={box} value={text} onChange={(e) => { setText(e.target.value); if (speaker.speaking) stopSpeaking() }}
          onKeyDown={onKey} maxLength={MAX_CHARS} disabled={busy} data-testid="answer-box" aria-label="Your answer"
          placeholder={mic.supported ? 'Tap the mic and speak, or type your answer…' : 'Type your answer. Explain your reasoning and give an example.'}
          className="block min-h-[96px] w-full resize-none rounded-t-xl bg-transparent px-4 py-3 text-sm outline-none placeholder:text-fg-subtle focus-visible:ring-0" />
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-2 py-2">
          <div className="flex items-center gap-2">
            {mic.supported && (
              <button type="button" onClick={toggleMic} disabled={busy} data-testid="mic"
                className={cn('flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition-colors',
                  mic.listening ? 'bg-danger text-white' : 'bg-primary-soft text-primary-soft-fg hover:bg-primary hover:text-primary-fg')}>
                {mic.listening
                  ? <><MicOff className="h-4 w-4" aria-hidden /> <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-white/70 motion-reduce:animate-none" /><span className="relative inline-flex h-2 w-2 rounded-full bg-white" /></span> Stop</>
                  : <><Mic className="h-4 w-4" aria-hidden /> Speak</>}
              </button>
            )}
            <span className="tabular text-xs text-fg-subtle">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')} · {words} words</span>
          </div>
          <div className="flex items-center gap-1">
            <button type="button" onClick={onSkip} disabled={busy}
              className="flex items-center gap-1 rounded-md px-2 py-1.5 text-sm text-fg-muted hover:bg-subtle hover:text-fg disabled:opacity-40">
              <SkipForward className="h-4 w-4" aria-hidden /> Skip
            </button>
            <Button size="sm" onClick={submit} disabled={busy || !text.trim()} loading={busy} data-testid="submit-answer">
              <Send className="h-4 w-4" /> Send
            </Button>
          </div>
        </div>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-fg-subtle">
        <span><kbd className="font-sans">Ctrl + Enter</kbd> to send{mic.supported ? ' · voice uses your browser’s speech service; check the text before sending' : ''}</span>
        {mic.supported && speaker.supported && speaker.enabled && (
          <label className="flex cursor-pointer items-center gap-1.5">
            <input type="checkbox" checked={autoListen} onChange={(e) => onAutoListen(e.target.checked)} className="accent-[rgb(var(--primary))]" />
            Start the mic after each question
          </label>
        )}
      </div>
    </div>
  )
}
