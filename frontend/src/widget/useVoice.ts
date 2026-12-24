import { useEffect, useRef, useState } from 'react'
import { MAX_MESSAGE_LENGTH } from './useChat'
import type { VoiceController } from './voice'

/**
 * The microphone, using the browser's own speech recognition. We never receive or store audio:
 * the browser gives us text, and that text is sent as an ordinary chat message.
 *
 * (Some browsers, such as Chrome, do send the audio to their own online service, which is why
 * clients switch this on themselves and the listening screen says so.)
 */

/** How long to wait for the last words after "I'm done talking" before sending what we have. */
export const STOP_TIMEOUT_MS = 1500

// Only the parts we use. Browsers disagree on the rest, and Safari still uses the webkit name.
interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
type RecognitionClass = new () => Recognition

function findRecognition(): RecognitionClass | undefined {
  const w = window as unknown as { SpeechRecognition?: RecognitionClass; webkitSpeechRecognition?: RecognitionClass }
  // Browsers only allow the microphone on https pages (and localhost).
  return window.isSecureContext === false ? undefined : (w.SpeechRecognition ?? w.webkitSpeechRecognition)
}

const NOTHING_HEARD = "We didn't hear anything. Tap the microphone to try again, or type your question."
const GENERAL_ERROR = "The microphone isn't working right now. Please type your question instead."
const ERRORS: Record<string, string> = {
  'not-allowed': "The microphone is blocked for this site. You can allow it in your browser's settings, or type your question.",
  'service-not-allowed': "Speech isn't available in this browser. Please type your question instead.",
  'audio-capture': "We couldn't find a microphone. Please type your question instead.",
  'no-speech': NOTHING_HEARD,
  network: "We couldn't turn your speech into text. Check your connection, or type your question.",
}

interface Session {
  recognition: Recognition
  text: string
  /** Set once the visitor presses "I'm done talking". */
  resolve?: (heard: string) => void
  timer?: ReturnType<typeof setTimeout>
}

/**
 * `onHeard` gets the words when the browser stops by itself after a pause. (When the visitor
 * presses the button instead, `stop()` returns them.) Undefined when there should be no mic button.
 */
export function useVoice(enabled: boolean, onHeard: (text: string) => void): VoiceController | undefined {
  const [status, setStatus] = useState<VoiceController['status']>('idle')
  const [transcript, setTranscript] = useState('')
  const [error, setError] = useState<string | null>(null)
  const session = useRef<Session | null>(null)
  const heard = useRef(onHeard)
  heard.current = onHeard

  /** Let go of the microphone. Late events from this session are ignored from here on. */
  function release(): Session | null {
    const ended = session.current
    session.current = null
    if (!ended) return null
    clearTimeout(ended.timer)
    ended.recognition.onresult = ended.recognition.onerror = ended.recognition.onend = null
    try {
      ended.recognition.abort()
    } catch {
      // already stopped
    }
    return ended
  }

  /** Listening is over, for any reason except the visitor cancelling. */
  function finish(problem: string | null) {
    const ended = release()
    if (!ended) return
    setStatus('idle')
    const text = ended.text.trim()
    if (ended.resolve) {
      if (!text) setError(problem ?? NOTHING_HEARD)
      ended.resolve(text)
    } else if (problem || !text) {
      setError(problem ?? NOTHING_HEARD) // after a failure the words may be cut off, so don't send them
    } else {
      heard.current(text)
    }
  }

  function start() {
    const Recognition = findRecognition()
    if (!Recognition || session.current) return
    setError(null)
    setTranscript('')
    try {
      // Everything up to start() must happen inside the tap, or browsers refuse the microphone.
      const recognition = new Recognition()
      recognition.lang = navigator.language || 'en-US'
      recognition.continuous = false // stop by itself after a pause, like a person would
      recognition.interimResults = true // show words while they are spoken
      const current: Session = { recognition, text: '' }
      session.current = current
      recognition.onresult = ({ results }) => {
        current.text = Array.from(results, (result) => result[0]?.transcript ?? '')
          .join('')
          .slice(0, MAX_MESSAGE_LENGTH)
        setTranscript(current.text)
      }
      recognition.onerror = (event) => finish(ERRORS[event.error] ?? GENERAL_ERROR)
      recognition.onend = () => finish(null)
      recognition.start()
      setStatus('listening')
    } catch {
      release()
      setStatus('idle')
      setError(GENERAL_ERROR)
    }
  }

  function stop(): Promise<string> {
    const current = session.current
    if (!current || current.resolve) return Promise.resolve('') // not listening, or a second press
    return new Promise((resolve) => {
      current.resolve = resolve
      // Some browsers never confirm that they stopped, so don't wait forever.
      current.timer = setTimeout(() => finish(null), STOP_TIMEOUT_MS)
      try {
        current.recognition.stop()
      } catch {
        finish(null)
      }
    })
  }

  function cancel() {
    release()?.resolve?.('')
    setStatus('idle')
    setTranscript('')
    setError(null)
  }

  useEffect(() => () => void release()?.resolve?.(''), []) // never leave the microphone on

  return enabled && findRecognition() ? { status, transcript, error, start, stop, cancel } : undefined
}
