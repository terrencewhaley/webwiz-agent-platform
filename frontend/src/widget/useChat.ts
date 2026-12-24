import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, FRIENDLY_MESSAGES, type Api, type ApiErrorKind, type ChatMessage } from './api'
import type { AnswerCard } from './cards'

/** The server accepts at most 30 messages of up to 4,000 characters each. */
export const MAX_HISTORY = 30
export const MAX_MESSAGE_LENGTH = 4000

export interface UiMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  /** Only on assistant replies. Never sent back to the server. */
  cards?: AnswerCard[]
}

export interface ChatError {
  kind: ApiErrorKind
  /** Ready-to-show wording for the visitor. */
  message: string
  retryAfterSeconds?: number
}

/** Everything a chat UI needs. The UI only draws this; it contains no networking or rules. */
export interface ChatController {
  /** The conversation to show. Starts with the business's greeting. */
  messages: UiMessage[]
  /** 'sending' while we wait for the assistant's reply. */
  status: 'idle' | 'sending' | 'error'
  error: ChatError | null
  /** True once the assistant has saved the visitor's contact details for the owner. */
  leadCaptured: boolean
  send(text: string): Promise<void>
  /** Try the last message again after an error (it isn't added to the chat a second time). */
  retry(): Promise<void>
  /** Start the conversation over. */
  reset(): void
}

/** What we send to the server: the recent history, without our own ids or cards. */
export function toApiMessages(messages: UiMessage[]): ChatMessage[] {
  return messages.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content }))
}

export function useChat(api: Api, tenant: string, greeting: string): ChatController {
  const nextId = useRef(1)
  const greetingMessage = useCallback(
    (): UiMessage => ({ id: 0, role: 'assistant', content: greeting }),
    [greeting],
  )

  const [messages, setMessages] = useState<UiMessage[]>(() => [greetingMessage()])
  const [status, setStatus] = useState<ChatController['status']>('idle')
  const [error, setError] = useState<ChatError | null>(null)
  const [leadCaptured, setLeadCaptured] = useState(false)

  // Always read the latest messages without re-creating the callbacks.
  const messagesRef = useRef(messages)
  messagesRef.current = messages
  const sending = useRef(false)
  const controller = useRef<AbortController | null>(null)

  useEffect(() => () => controller.current?.abort(), []) // cancel the request if the widget goes away

  const ask = useCallback(
    async (history: UiMessage[]) => {
      sending.current = true
      setStatus('sending')
      setError(null)
      controller.current = new AbortController()
      try {
        const result = await api.sendChat(tenant, toApiMessages(history), controller.current.signal)
        const answer: UiMessage = { id: nextId.current++, role: 'assistant', content: result.reply }
        if (result.cards) answer.cards = result.cards
        setMessages((current) => [...current, answer])
        if (result.lead_captured) setLeadCaptured(true)
        setStatus('idle')
      } catch (caught) {
        if (controller.current?.signal.aborted) return // the widget was removed; nothing to show
        const kind: ApiErrorKind = caught instanceof ApiError ? caught.kind : 'unavailable'
        setError({
          kind,
          message: FRIENDLY_MESSAGES[kind],
          retryAfterSeconds: caught instanceof ApiError ? caught.retryAfterSeconds : undefined,
        })
        setStatus('error')
      } finally {
        sending.current = false
      }
    },
    [api, tenant],
  )

  const send = useCallback(
    async (text: string) => {
      const content = text.trim()
      if (!content || sending.current) return
      if (content.length > MAX_MESSAGE_LENGTH) {
        setError({ kind: 'invalid', message: FRIENDLY_MESSAGES.invalid })
        setStatus('error')
        return
      }
      const history: UiMessage[] = [...messagesRef.current, { id: nextId.current++, role: 'user', content }]
      setMessages(history)
      await ask(history)
    },
    [ask],
  )

  const retry = useCallback(async () => {
    const current = messagesRef.current
    if (sending.current || current[current.length - 1]?.role !== 'user') return
    await ask(current)
  }, [ask])

  const reset = useCallback(() => {
    controller.current?.abort()
    sending.current = false
    setMessages([greetingMessage()])
    setStatus('idle')
    setError(null)
    setLeadCaptured(false)
  }, [greetingMessage])

  return { messages, status, error, leadCaptured, send, retry, reset }
}
