import type { UiMessage } from './useChat'

/**
 * Cards the assistant can attach to a reply: things to tap instead of text to read.
 *
 * The server decides which card to show; the widget only draws it. When the visitor uses a card,
 * the widget sends an ordinary chat message (for example "2 Sourdough, 1 Rye"), so cards add no
 * new way to write data, and the conversation still reads correctly without them.
 *
 * Until /v1/chat returns cards, every reply is text only and nothing here is shown.
 */
export interface ChoiceOption {
  label: string
  detail?: string
  /** Ready to show, for example "$9". Always from the business's own data. */
  price?: string
  /** Starting amount on a quantity card, when the visitor already said it ("one rye, please"). */
  quantity?: number
}

export type AnswerCard =
  /** Pick one option, or with `quantity: true`, choose how many of each. */
  | { type: 'choices'; options: ChoiceOption[]; quantity?: boolean }
  /** Times to ASK for. The business still confirms; this isn't live availability. */
  | { type: 'times'; times: { day: string; time: string }[] }
  /** Name plus phone or email. */
  | { type: 'contact' }
  /** A page to open, such as the client's booking page. */
  | { type: 'link'; label: string; url: string }

export type MessageWithCards = UiMessage & { cards?: AnswerCard[] }

/** Only https links are ever drawn. Anything else (javascript:, data:, http:) returns null. */
export function safeLink(value: string): URL | null {
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && !url.username && !url.password ? url : null
  } catch {
    return null
  }
}

/** "2 Sourdough, 1 Rye" */
export function describeQuantities(options: ChoiceOption[], quantities: number[]): string {
  return options
    .map((option, i) => (quantities[i] ? `${quantities[i]} ${option.label}` : ''))
    .filter(Boolean)
    .join(', ')
}
