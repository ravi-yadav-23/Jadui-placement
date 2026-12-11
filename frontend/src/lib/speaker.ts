/**
 * Read text aloud with the browser's built-in speech synthesis (free, on-device or the browser's own service).
 *
 *   const speaker = useSpeaker('voice:interview', true)   // remembers on/off per feature; default on here
 *   speaker.speak(question, turnId)                        // stops anything already playing
 *
 * Prefers an Indian-English voice, then British or American English. Long text is split into sentences,
 * because some browsers (Chrome) cut a single utterance off after about 15 seconds.
 */
import { useCallback, useEffect, useState } from 'react'

const MAX_CHUNK = 220

function synth(): SpeechSynthesis | null {
  return typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis : null
}

function pickVoice(): SpeechSynthesisVoice | null {
  const voices = synth()?.getVoices() ?? []
  for (const lang of ['en-IN', 'en-GB', 'en-US']) {
    const match = voices.find((v) => v.lang.replace('_', '-') === lang)
    if (match) return match
  }
  return voices.find((v) => v.lang.toLowerCase().startsWith('en')) ?? null
}

/** Markdown and symbols out, so the voice reads words ("**Tip**" -> "Tip", "- item" -> "item"). */
export function speakable(text: string): string {
  return text
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/^#{1,4}\s+/gm, '')
    .replace(/^\s*(?:[-*•]|\d+[.)])\s+/gm, '')
    .replace(/\[X\]/g, 'your number')
    .replace(/\s+/g, ' ')
    .trim()
}

function chunks(text: string): string[] {
  const sentences = text.match(/[^.!?]+[.!?]*\s*/g) ?? [text]
  const out: string[] = []
  let current = ''
  for (const sentence of sentences) {
    if ((current + sentence).length > MAX_CHUNK && current) {
      out.push(current.trim())
      current = ''
    }
    current += sentence
  }
  if (current.trim()) out.push(current.trim())
  return out
}

export function useSpeaker(storageKey: string, defaultOn = false) {
  const [supported, setSupported] = useState(false)
  const [enabled, setEnabledState] = useState(false)
  const [speaking, setSpeaking] = useState<string | null>(null)   // id of what is being read, if anything

  useEffect(() => {
    setSupported(synth() !== null)
    const saved = typeof localStorage !== 'undefined' ? localStorage.getItem(storageKey) : null
    setEnabledState(saved === null ? defaultOn : saved === '1')
    synth()?.getVoices()   // starts loading the voice list, which some browsers fill in asynchronously
  }, [storageKey, defaultOn])

  useEffect(() => () => synth()?.cancel(), [])

  const stop = useCallback(() => {
    synth()?.cancel()
    setSpeaking(null)
  }, [])

  const setEnabled = useCallback((on: boolean) => {
    setEnabledState(on)
    try { localStorage.setItem(storageKey, on ? '1' : '0') } catch { /* private mode */ }
    if (!on) stop()
  }, [storageKey, stop])

  /** Read `text` aloud; `onEnd` runs when it finishes (not when it is stopped). */
  const speak = useCallback((text: string, id = 'speech', onEnd?: () => void) => {
    const s = synth()
    if (!s) return
    s.cancel()
    const parts = chunks(speakable(text))
    if (!parts.length) return
    const voice = pickVoice()
    setSpeaking(id)
    parts.forEach((part, i) => {
      const u = new SpeechSynthesisUtterance(part)
      if (voice) { u.voice = voice; u.lang = voice.lang } else { u.lang = 'en-IN' }
      u.rate = 1
      if (i === parts.length - 1) {
        u.onend = () => { setSpeaking(null); onEnd?.() }
        u.onerror = () => setSpeaking(null)
      }
      s.speak(u)
    })
  }, [])

  return { supported, enabled, setEnabled, speak, stop, speaking }
}
