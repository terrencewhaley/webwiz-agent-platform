import { useState, type FormEvent } from 'react'
import { describeQuantities, safeLink, type AnswerCard, type ChoiceOption } from './cards'
import { Icon } from './icons'
import { canAnimate } from './motion'

/** Sends a chat message. `from` is the button used, so it can grow into the next step. */
export type SendFrom = (text: string, from: Element | null) => void

interface CardProps {
  disabled: boolean
  onSend: SendFrom
}

const TILE = 'ww-press rounded-[18px] bg-card p-4 text-left text-surface disabled:opacity-60'
const MAIN_BUTTON = 'ww-press min-h-14 w-full rounded-[18px] bg-bright px-5 text-[17px] font-bold text-surface disabled:opacity-60'
const FIELD = 'h-12 w-full rounded-xl border border-gray-500 bg-white px-3.5 text-[16px] font-normal text-gray-900'

export function AnswerCards({ cards, ...props }: CardProps & { cards: AnswerCard[] }) {
  return (
    <div data-ww="cards" className="mt-4 space-y-3">
      {cards.map((card, i) => {
        switch (card.type) {
          case 'choices':
            return card.quantity ? (
              <QuantityCard key={i} options={card.options} {...props} />
            ) : (
              <ChoiceCard key={i} options={card.options} {...props} />
            )
          case 'times':
            return <TimesCard key={i} times={card.times} {...props} />
          case 'contact':
            return <ContactCard key={i} {...props} />
          case 'link':
            return <LinkCard key={i} label={card.label} url={card.url} />
          default:
            return null // a card type from a newer server: skip it, the reply text still makes sense
        }
      })}
    </div>
  )
}

function ChoiceCard({ options, disabled, onSend }: CardProps & { options: ChoiceOption[] }) {
  return (
    <div className="ww-stagger grid grid-cols-[repeat(auto-fit,minmax(min(190px,100%),1fr))] gap-2.5">
      {options.map((option, i) => (
        <button key={i} type="button" disabled={disabled} onClick={(e) => onSend(option.label, e.currentTarget)} className={TILE}>
          <span className="flex justify-between gap-3 text-[17px] font-bold leading-snug">
            <span className="min-w-0 break-words">{option.label}</span>
            {option.price && <span>{option.price}</span>}
          </span>
          {option.detail && <span className="mt-1 block text-[14px]">{option.detail}</span>}
        </button>
      ))}
    </div>
  )
}

const MAX_QUANTITY = 20

function QuantityCard({ options, disabled, onSend }: CardProps & { options: ChoiceOption[] }) {
  const [quantities, setQuantities] = useState(() => options.map((o) => Math.min(MAX_QUANTITY, Math.max(0, Math.trunc(o.quantity ?? 0) || 0))))
  const summary = describeQuantities(options, quantities)

  function change(index: number, by: number, button: HTMLElement) {
    setQuantities((all) => all.map((n, i) => (i === index ? Math.min(MAX_QUANTITY, Math.max(0, n + by)) : n)))
    const number = button.parentElement?.querySelector('output') ?? null
    if (canAnimate(number)) {
      number.animate([{ transform: `translateY(${by * 14}px)`, opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 220, easing: 'ease-out' })
    }
  }

  return (
    <div className="space-y-2.5">
      <div className="ww-stagger grid grid-cols-[repeat(auto-fit,minmax(min(190px,100%),1fr))] gap-2.5">
        {options.map((option, i) => (
          <div key={i} className={`flex items-center justify-between gap-3 rounded-[18px] p-3.5 text-surface transition-colors sm:flex-col sm:items-stretch ${quantities[i] ? 'bg-bright' : 'bg-card'}`}>
            <div className="min-w-0 text-[17px] font-bold leading-snug sm:flex sm:justify-between sm:gap-3">
              <div className="break-words">{option.label}</div>
              {option.price && <div>{option.price}</div>}
            </div>
            <div className="flex shrink-0 items-center gap-2.5 sm:justify-between">
              <button type="button" aria-label={`One less ${option.label}`} disabled={disabled || !quantities[i]} onClick={(e) => change(i, -1, e.currentTarget)} className="ww-press h-11 w-11 rounded-full bg-surface text-[22px] font-semibold leading-none text-white disabled:opacity-40">
                −
              </button>
              <output aria-label={`${option.label} quantity`} className="block min-w-7 text-center text-[22px] font-bold leading-none">
                {quantities[i]}
              </output>
              <button type="button" aria-label={`One more ${option.label}`} disabled={disabled || quantities[i] === MAX_QUANTITY} onClick={(e) => change(i, 1, e.currentTarget)} className="ww-press h-11 w-11 rounded-full bg-surface text-[22px] font-semibold leading-none text-white disabled:opacity-40">
                +
              </button>
            </div>
          </div>
        ))}
      </div>
      <button type="button" disabled={disabled || !summary} onClick={(e) => onSend(summary, e.currentTarget)} className={MAIN_BUTTON}>
        {summary ? 'Continue' : 'Add an item to continue'}
      </button>
    </div>
  )
}

function TimesCard({ times, disabled, onSend }: CardProps & { times: { day: string; time: string }[] }) {
  return (
    <div>
      <div className="ww-stagger grid grid-cols-[repeat(auto-fit,minmax(min(150px,45%),1fr))] gap-2.5">
        {times.map(({ day, time }, i) => (
          <button key={i} type="button" disabled={disabled} onClick={(e) => onSend(`${day} at ${time}`, e.currentTarget)} className={TILE}>
            <span className="block text-[14px]">{day} </span>
            <span className="block text-[22px] font-bold leading-tight tracking-tight">{time}</span>
          </button>
        ))}
      </div>
      <p className="mt-2.5 text-[14px] text-muted">These are requests. The business will confirm your time.</p>
    </div>
  )
}

function ContactCard({ disabled, onSend }: CardProps) {
  const [name, setName] = useState('')
  const [contact, setContact] = useState('')
  const [problem, setProblem] = useState(false)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Same rule as the server's capture_lead tool: an email address, or at least 7 digits.
    if (!name.trim() || (!contact.includes('@') && contact.replace(/\D/g, '').length < 7)) {
      setProblem(true)
      return
    }
    onSend(
      `My name is ${name.trim()}. You can reach me at ${contact.trim()}. Please have someone contact me.`,
      event.currentTarget.querySelector('button[type=submit]'),
    )
  }

  return (
    <form onSubmit={submit} noValidate className="ww-print space-y-3 rounded-[22px] bg-card p-5 text-surface">
      <label className="block space-y-1 text-[14px] font-semibold">
        <span>Your name</span>
        <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={255} disabled={disabled} className={FIELD} />
      </label>
      <label className="block space-y-1 text-[14px] font-semibold">
        <span>Phone or email</span>
        <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={255} disabled={disabled} className={FIELD} />
      </label>
      {problem && (
        <p role="alert" className="text-[14px] font-semibold text-red-800">
          Please add your name and a phone number or email address.
        </p>
      )}
      <button type="submit" disabled={disabled} className="ww-press min-h-12 w-full rounded-[14px] bg-surface px-5 text-[16px] font-bold text-white disabled:opacity-60">
        Send my details
      </button>
    </form>
  )
}

function LinkCard({ label, url }: { label: string; url: string }) {
  const link = safeLink(url)
  if (!link) return null
  return (
    <a href={link.href} target="_blank" rel="noopener noreferrer" className="ww-press flex min-h-16 items-center justify-between gap-4 rounded-[18px] bg-bright px-5 py-3 text-surface">
      <span className="min-w-0">
        <span className="block text-[17px] font-bold leading-snug">{label}</span>
        <span className="block break-words text-[14px]">{link.host}</span>
      </span>
      <Icon name="open" />
    </a>
  )
}
