import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from 'react'
import type { WidgetConfig } from './api'
import { readableTextColor, sanitizeColor } from './color'
import type { ChatController } from './useChat'

/**
 * ============================================================================
 *  THIS IS YOUR FILE. Replace everything here with your own design.
 * ============================================================================
 * It's a deliberately plain starting point that already works end to end.
 *
 * What you get (props):
 *   config.business_name / welcome_message / theme_color   -> what to display
 *   chat.messages  chat.status  chat.error  chat.leadCaptured
 *   chat.send(text)  chat.retry()  chat.reset()
 *
 * What you must keep (the tests rely on these hooks): see docs/widget-ui-guide.md.
 *   data-ww="launcher" | "panel" | "messages" | "input" | "send"
 */
export interface ChatWidgetProps {
  config: WidgetConfig
  chat: ChatController
}

export function ChatWidget({ config, chat }: ChatWidgetProps) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const accent = sanitizeColor(config.theme_color)
  const theme = { '--ww-accent': accent, '--ww-on-accent': readableTextColor(accent) } as CSSProperties

  useEffect(() => {
    listRef.current?.scrollTo?.({ top: listRef.current.scrollHeight })
  }, [chat.messages, chat.status, open])

  useEffect(() => {
    if (open) inputRef.current?.focus()
  }, [open])

  function submit(event: FormEvent) {
    event.preventDefault()
    const text = draft
    setDraft('')
    void chat.send(text)
  }

  return (
    <div style={theme} className="fixed bottom-5 right-5 flex flex-col items-end gap-3">
      {open && (
        <section
          data-ww="panel"
          role="dialog"
          aria-label={`Chat with ${config.business_name}`}
          // Keep keystrokes inside the widget: host sites often have page-wide shortcuts
          // ("/" to search, "s" to open a menu) that would otherwise swallow what the visitor types.
          onKeyDown={(e) => {
            e.stopPropagation()
            if (e.key === 'Escape') setOpen(false)
          }}
          onKeyUp={(e) => e.stopPropagation()}
          onKeyPress={(e) => e.stopPropagation()}
          className="flex h-[480px] max-h-[calc(100vh-110px)] w-[360px] max-w-[calc(100vw-40px)] flex-col overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-black/10"
        >
          <header className="flex items-center justify-between bg-accent px-4 py-3 text-on-accent">
            <strong className="text-base">{config.business_name}</strong>
            <button type="button" aria-label="Close chat" onClick={() => setOpen(false)} className="rounded px-2 py-1 text-lg leading-none">
              ×
            </button>
          </header>

          <div ref={listRef} data-ww="messages" role="log" aria-live="polite" className="flex-1 space-y-2 overflow-y-auto p-4">
            {chat.messages.map((m) => (
              <p
                key={m.id}
                className={
                  m.role === 'user'
                    ? 'ml-auto w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-2xl bg-accent px-3 py-2 text-on-accent'
                    : 'w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-2xl bg-gray-100 px-3 py-2'
                }
              >
                {m.content}
              </p>
            ))}
            {chat.status === 'sending' && <p className="text-gray-500">Typing…</p>}
            {chat.leadCaptured && <p className="text-center text-xs text-gray-500">Thanks! The team has your details.</p>}
            {chat.error && (
              <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-red-800">
                {chat.error.message}{' '}
                {chat.error.kind !== 'forbidden' && chat.error.kind !== 'limit_reached' && (
                  <button type="button" onClick={() => void chat.retry()} className="underline">
                    Try again
                  </button>
                )}
              </p>
            )}
          </div>

          <form onSubmit={submit} className="flex gap-2 border-t border-gray-200 p-3">
            <input
              ref={inputRef}
              data-ww="input"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Type your message"
              aria-label="Your message"
              maxLength={4000}
              className="min-w-0 flex-1 rounded-lg border border-gray-300 px-3 py-2"
            />
            <button
              data-ww="send"
              type="submit"
              disabled={chat.status === 'sending'}
              className="rounded-lg bg-accent px-4 py-2 font-semibold text-on-accent disabled:opacity-50"
            >
              Send
            </button>
          </form>
        </section>
      )}

      <button
        data-ww="launcher"
        type="button"
        aria-label={open ? 'Close chat' : `Open chat with ${config.business_name}`}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="h-14 w-14 rounded-full bg-accent text-2xl text-on-accent shadow-xl"
      >
        {open ? '×' : '💬'}
      </button>
    </div>
  )
}
