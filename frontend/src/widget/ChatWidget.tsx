import { useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from 'react'
import { AnswerCards } from './AnswerCards'
import type { WidgetConfig } from './api'
import { readableTextColor, sanitizeColor } from './color'
import { Icon, type IconName } from './icons'
import { growFrom, useSmoothHeight } from './motion'
import { buildPalette } from './palette'
import type { ChatController, UiMessage } from './useChat'
import type { VoiceController } from './voice'

/**
 * The chat bar: a slim bar at the bottom of the page that opens into a panel.
 *
 *   closed     a bar with a suggested question (and a mic, when `voice` is given)
 *   home       the greeting and three questions to tap
 *   talking    the conversation, with cards under the latest reply
 *   listening  the visitor is speaking; their words appear as they are heard
 *
 * This file only draws. Chat rules live in useChat.ts, colors in palette.ts, movement in motion.ts.
 * The data-ww attributes are what the browser tests look for: see docs/widget-ui-guide.md.
 */
export interface ChatWidgetProps {
  config: WidgetConfig
  chat: ChatController
  /** Leave out when the browser can't listen. The mic buttons then don't appear. */
  voice?: VoiceController
}

// The same for every client, so only questions any business can be asked.
const STARTERS: { text: string; icon: IconName; look: string }[] = [
  { text: 'What are your hours?', icon: 'clock', look: 'bg-bright text-surface' },
  { text: 'What do you charge?', icon: 'tag', look: 'bg-card text-surface' },
  { text: 'Can I book a time?', icon: 'calendar', look: 'bg-accent text-on-accent' },
]
const BAR_PROMPTS = [...STARTERS.map((s) => s.text), 'Ask us anything']
const ICON_BUTTON = 'ww-press flex h-11 w-11 shrink-0 items-center justify-center rounded-full'

const greetingSize = (text: string) =>
  text.length > 160 ? 'text-[18px] leading-snug' : text.length > 70 ? 'text-[26px] leading-tight' : 'text-[34px] leading-none sm:text-[46px]'

export function ChatWidget({ config, chat, voice }: ChatWidgetProps) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState('')
  const [leadAfter, setLeadAfter] = useState<number | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const cover = useRef<HTMLDivElement>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const wasOpen = useRef(false)
  const moving = useRef(false)

  const theme = useMemo(() => {
    const accent = sanitizeColor(config.theme_color)
    const colors = buildPalette(accent)
    return {
      '--ww-accent': accent,
      '--ww-on-accent': readableTextColor(accent),
      '--ww-surface': colors.surface,
      '--ww-bright': colors.bright,
      '--ww-card': colors.card,
      '--ww-muted': colors.muted,
    } as CSSProperties
  }, [config.theme_color])

  const greeting = chat.messages[0]?.content ?? config.welcome_message
  const conversation = chat.messages.slice(1)
  const last = conversation[conversation.length - 1]
  const talking = conversation.length > 0
  const listening = open && voice?.status === 'listening'
  const sending = chat.status === 'sending'
  // Trying again can't fix these two, so the message box goes away as well.
  const stopped = chat.error?.kind === 'forbidden' || chat.error?.kind === 'limit_reached'

  useSmoothHeight(box, `${open}|${listening}|${chat.messages.length}|${chat.status}`)

  // Go to the message box. On a touch screen that would pop up the keyboard and cover the
  // suggestions, so there focus goes to the panel instead.
  function focusPanel() {
    const touch = window.matchMedia?.('(pointer: coarse)').matches
    if (touch || !input.current) scroller.current?.focus({ preventScroll: true })
    else input.current.focus()
  }

  // Keyboard users must never be dropped back at the top of the page: opening goes to the panel,
  // closing goes back to the bar, and so does the end of listening (its buttons disappear).
  useEffect(() => {
    if (open && !listening) focusPanel()
    else if (!open && wasOpen.current) launcher.current?.focus()
    wasOpen.current = open
  }, [open, listening])

  // Put the visitor's latest question at the top, so a long answer is read from its beginning.
  useEffect(() => {
    const el = scroller.current
    const questions = el?.querySelectorAll<HTMLElement>('[data-question]')
    const latest = questions?.[questions.length - 1]
    if (el) el.scrollTop = latest ? latest.offsetTop - 8 : 0
  }, [chat.messages.length, chat.status, open])

  // Remember which reply saved the contact details, so the confirmation stays with it.
  useEffect(() => {
    if (!chat.leadCaptured) setLeadAfter(null)
    else setLeadAfter((id) => id ?? chat.messages[chat.messages.length - 1]?.id ?? null)
  }, [chat.leadCaptured, chat.messages])

  function moveOn(from: Element | null, next: () => void) {
    if (moving.current) return
    moving.current = true
    growFrom(from, box.current, cover.current, () => {
      moving.current = false
      next()
    })
  }

  const sendFrom = (text: string, from: Element | null) => {
    if (sending) return
    voice?.cancel() // clears an old microphone message
    moveOn(from, () => {
      focusPanel() // the button that was tapped is about to disappear
      void chat.send(text)
    })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (sending || !draft.trim()) return
    voice?.cancel()
    void chat.send(draft)
    setDraft('')
  }

  function listen(from: Element) {
    if (moving.current) return // otherwise the mic could be on with nothing on screen to show it
    // Started right away, not after the animation: browsers only allow the mic during a tap.
    voice?.start()
    moveOn(from, () => setOpen(true))
  }

  async function doneTalking() {
    const heard = (await voice?.stop())?.trim()
    if (heard) void chat.send(heard)
  }

  function close() {
    voice?.cancel()
    setOpen(false)
  }

  return (
    <div
      ref={box}
      style={theme}
      className={`fixed bottom-3 left-1/2 flex -translate-x-1/2 flex-col justify-end overflow-hidden rounded-[32px] text-[16px] shadow-2xl transition-[width,background-color] duration-300 motion-reduce:transition-none sm:bottom-5 ${
        open ? 'w-[min(780px,calc(100vw-24px))]' : 'w-[min(400px,calc(100vw-24px))]'
      } ${listening ? 'bg-bright text-surface' : 'bg-surface text-white'}`}
    >
      <div ref={cover} aria-hidden="true" className="pointer-events-none absolute inset-0 z-10 opacity-0" />

      {open ? (
        <section
          data-ww="panel"
          role="dialog"
          aria-label={`Chat with ${config.business_name}`}
          // Keep keystrokes inside the widget: host sites often have page-wide shortcuts
          // ("/" to search, "s" to open a menu) that would otherwise swallow what the visitor types.
          onKeyDown={(e) => {
            e.stopPropagation()
            if (e.key === 'Escape') close()
          }}
          onKeyUp={(e) => e.stopPropagation()}
          onKeyPress={(e) => e.stopPropagation()}
        >
          <header className="flex items-center gap-1 pl-6 pr-3 pt-3">
            <span className={`min-w-0 flex-1 truncate text-[14px] ${listening ? '' : 'text-muted'}`}>{config.business_name} AI assistant</span>
            {talking && !listening && (
              <button type="button" aria-label="Start over" onClick={() => chat.reset()} className={ICON_BUTTON}>
                <Icon name="restart" />
              </button>
            )}
            <button type="button" aria-label="Close chat" onClick={close} className={ICON_BUTTON}>
              <Icon name="close" />
            </button>
          </header>

          {listening && voice ? (
            <Listening voice={voice} onDone={() => void doneTalking()} />
          ) : (
            <>
              <div ref={scroller} tabIndex={-1} className="ww-scroll relative max-h-[min(560px,calc(100vh-170px))] overflow-y-auto px-6 pb-2 pt-1 outline-none">
                <div data-ww="messages" role="log" aria-live="polite" className="space-y-4">
                  {!talking && (
                    <p className={`ww-word whitespace-pre-wrap break-words pb-2 pt-1 font-bold tracking-tight ${greetingSize(greeting)}`}>{greeting}</p>
                  )}
                  {conversation.map((message) => (
                    <Message
                      key={message.id}
                      message={message}
                      isLast={message === last}
                      saved={message.id === leadAfter}
                      // Only the newest cards can be used: older ones belong to a question already answered.
                      cards={message === last && !sending ? message.cards : undefined}
                      onSend={sendFrom}
                    />
                  ))}
                  {sending && (
                    <p className="flex items-center gap-3 text-muted">
                      <span aria-hidden="true" className="flex gap-1">
                        <i className="ww-dot" />
                        <i className="ww-dot" />
                        <i className="ww-dot" />
                      </span>
                      Looking that up
                    </p>
                  )}
                  {(chat.error ?? voice?.error) && (
                    <div role="alert" className="space-y-3 rounded-[18px] bg-red-50 p-4 text-[15px] text-red-900">
                      <p>{chat.error?.message ?? voice?.error}</p>
                      {chat.error && !stopped && (
                        <button type="button" onClick={() => void chat.retry()} className="ww-press min-h-11 rounded-xl border border-red-900 px-4 font-semibold">
                          Try again
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {!talking && !stopped && (
                  <div className="ww-stagger mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                    {STARTERS.map(({ text, icon, look }) => (
                      <button
                        key={text}
                        type="button"
                        onClick={(e) => sendFrom(text, e.currentTarget)}
                        className={`ww-press flex items-center gap-4 rounded-[22px] p-4 text-left text-[18px] font-bold leading-tight sm:min-h-[150px] sm:flex-col sm:items-start sm:justify-between ${look}`}
                      >
                        <Icon name={icon} size={36} />
                        <span>{text}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {stopped ? (
                <div className="h-4" />
              ) : (
                <form onSubmit={submit} className="p-3">
                  <div className="flex items-center gap-1 rounded-[24px] border border-muted p-1 pl-5 focus-within:ring-2 focus-within:ring-white">
                    <input
                      ref={input}
                      data-ww="input"
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      placeholder={talking ? 'Ask another question' : 'Or ask anything'}
                      aria-label="Your message"
                      autoComplete="off"
                      maxLength={4000}
                      className="h-11 min-w-0 flex-1 bg-transparent text-[17px] text-white outline-none placeholder:text-muted"
                    />
                    {voice && (
                      <button type="button" aria-label="Talk instead" disabled={sending} onClick={(e) => listen(e.currentTarget)} className={`${ICON_BUTTON} disabled:opacity-50`}>
                        <Icon name="mic" />
                      </button>
                    )}
                    <button data-ww="send" type="submit" aria-label="Send" disabled={sending} className={`${ICON_BUTTON} bg-bright text-surface disabled:opacity-50`}>
                      <Icon name="send" />
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
        </section>
      ) : (
        <div className="flex items-center pr-3">
          <button
            ref={launcher}
            data-ww="launcher"
            type="button"
            aria-label={`Open chat with ${config.business_name}`}
            aria-expanded={false}
            onClick={() => setOpen(true)}
            className="flex h-[68px] min-w-0 flex-1 items-center gap-4 rounded-[32px] pl-6 pr-3 text-left text-[18px] font-semibold"
          >
            <span aria-hidden="true" className="flex h-6 shrink-0 items-center gap-1">
              <i className="ww-beat h-3.5" />
              <i className="ww-beat h-6" />
              <i className="ww-beat h-4" />
            </span>
            <BarPrompt />
          </button>
          {voice && !stopped && (
            <button type="button" aria-label={`Talk to ${config.business_name}`} disabled={sending} onClick={(e) => listen(e.currentTarget)} className={`${ICON_BUTTON} bg-bright text-surface disabled:opacity-50`}>
              <Icon name="mic" />
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** Shows each suggested question once, then rests. Text that never stops changing is a distraction. */
function BarPrompt() {
  const [index, setIndex] = useState(() =>
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? BAR_PROMPTS.length - 1 : 0,
  )
  useEffect(() => {
    if (index >= BAR_PROMPTS.length - 1) return
    const timer = setTimeout(() => setIndex(index + 1), 3000)
    return () => clearTimeout(timer)
  }, [index])
  return (
    <span key={index} className="ww-word truncate">
      {BAR_PROMPTS[index]}
    </span>
  )
}

interface MessageProps {
  message: UiMessage
  isLast: boolean
  saved: boolean
  cards: UiMessage['cards']
  onSend: (text: string, from: Element | null) => void
}

function Message({ message, isLast, saved, cards, onSend }: MessageProps) {
  if (message.role === 'user') {
    return (
      <p data-question className="whitespace-pre-wrap break-words pt-1 text-[16px] text-bright">
        {message.content}
      </p>
    )
  }
  // A short, current answer is shown large. Long or older ones use a comfortable reading size.
  const large = isLast && message.content.length <= 180
  return (
    <div>
      <p className={`ww-come whitespace-pre-wrap break-words ${large ? 'text-[22px] font-semibold leading-snug tracking-tight sm:text-[26px]' : 'text-[16px] leading-relaxed'}`}>
        {message.content}
      </p>
      {saved && (
        <div className="ww-print mt-4 flex items-center gap-4 rounded-[22px] bg-card p-5 text-[18px] font-bold leading-snug text-surface">
          <svg aria-hidden="true" width="44" height="44" viewBox="0 0 56 56" className="ww-stamp shrink-0">
            <circle cx="28" cy="28" r="28" fill="currentColor" />
            <path d="M16 29l8 8 16-18" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" strokeDasharray="44" className="ww-draw" />
          </svg>
          Thanks! The team has your details.
        </div>
      )}
      {cards && cards.length > 0 && <AnswerCards cards={cards} disabled={false} onSend={onSend} />}
    </div>
  )
}

// Fixed heights, not real sound levels: they show that the mic is on, nothing more.
const WAVE = Array.from({ length: 29 }, (_, i) => ({ height: 34 + ((i * 53) % 110), delay: -(i % 7) * 0.17, duration: 0.9 + (i % 4) * 0.13 }))

function Listening({ voice, onDone }: { voice: VoiceController; onDone: () => void }) {
  return (
    <div className="px-6 pb-6">
      <div aria-hidden="true" className="flex h-[150px] items-center justify-between">
        {WAVE.map((bar, i) => (
          <i key={i} className="ww-wave w-[2%] rounded-full bg-surface" style={{ height: bar.height, animationDelay: `${bar.delay}s`, animationDuration: `${bar.duration}s` }} />
        ))}
      </div>
      <p className="mt-4 font-semibold">Listening</p>
      <p aria-live="polite" className="mb-5 mt-1 min-h-[1.05em] break-words text-[30px] font-bold leading-[1.05] tracking-tight sm:text-[42px]">
        {voice.transcript || 'Go ahead, ask your question'}
      </p>
      <div className="flex gap-2.5">
        <button type="button" autoFocus onClick={onDone} className="ww-press min-h-14 flex-1 rounded-[20px] bg-surface px-4 text-[17px] font-bold text-white">
          I'm done talking
        </button>
        <button type="button" onClick={() => voice.cancel()} className="ww-press min-h-14 rounded-[20px] border-2 border-surface px-4 text-[17px] font-bold">
          Type instead
        </button>
      </div>
      <p className="mt-4 text-[14px]">Your browser may use an online service to turn speech into text.</p>
    </div>
  )
}
