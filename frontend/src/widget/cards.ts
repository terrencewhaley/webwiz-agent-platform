/**
 * Cards the assistant can attach to a reply: things to tap instead of text to read.
 *
 * The server decides which card to show; the widget only draws it. When the visitor uses a card,
 * the widget sends an ordinary chat message (for example "2 Sourdough, 1 Rye"), so cards add no
 * new way to write data, and the conversation still reads correctly without them.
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

// --- Checking cards from the server ---------------------------------------------------
//
// The same limits as backend/app/chat_schemas.py, checked again here because a wrong or
// hijacked response must not be drawn just because it claims to be a card.

const MAX_CARDS = 2
const MAX_OPTIONS = 8
const MAX_TIMES = 12
const MAX_QUANTITY = 20

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null

/** Non-blank text of at most `max` characters (counted like the server does, so an emoji is one). */
const isText = (value: unknown, max: number): value is string =>
  typeof value === 'string' && value.trim() !== '' && [...value].length <= max

/** An optional field: absent (or null) is fine, but if it's there it must be valid. */
const isOptional = (value: unknown, valid: (value: unknown) => boolean) => value === undefined || value === null || valid(value)

function parseOption(value: unknown): ChoiceOption | null {
  if (
    !isRecord(value) ||
    !isText(value.label, 80) ||
    !isOptional(value.detail, (v) => isText(v, 160)) ||
    !isOptional(value.price, (v) => isText(v, 20)) ||
    !isOptional(value.quantity, (v) => Number.isInteger(v) && (v as number) >= 0 && (v as number) <= MAX_QUANTITY)
  ) {
    return null
  }
  const option: ChoiceOption = { label: value.label }
  if (value.detail) option.detail = value.detail as string
  if (value.price) option.price = value.price as string
  if (typeof value.quantity === 'number') option.quantity = value.quantity
  return option
}

function parseTime(value: unknown): { day: string; time: string } | null {
  return isRecord(value) && isText(value.day, 40) && isText(value.time, 20) ? { day: value.day, time: value.time } : null
}

/** Every item parsed, or null if the list is empty, too long, or has any bad item. */
function parseList<T>(value: unknown, max: number, parse: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value) || value.length === 0 || value.length > max) return null
  const items = value.map(parse)
  return items.every((item) => item !== null) ? (items as T[]) : null
}

/** One card with only the fields we know, or null if anything about it is wrong. */
function parseCard(value: unknown): AnswerCard | null {
  if (!isRecord(value)) return null
  switch (value.type) {
    case 'choices': {
      const options = parseList(value.options, MAX_OPTIONS, parseOption)
      if (!options || !isOptional(value.quantity, (v) => typeof v === 'boolean')) return null
      return { type: 'choices', options, quantity: value.quantity === true }
    }
    case 'times': {
      const times = parseList(value.times, MAX_TIMES, parseTime)
      return times && { type: 'times', times }
    }
    case 'contact':
      return { type: 'contact' }
    case 'link':
      return isText(value.label, 80) && isText(value.url, 2000) && safeLink(value.url)
        ? { type: 'link', label: value.label, url: value.url }
        : null
    default:
      return null // a card type from a newer server
  }
}

/** The usable cards. Bad ones are dropped and this never throws: the reply text matters more. */
export function parseCards(value: unknown): AnswerCard[] {
  if (!Array.isArray(value)) return []
  return value
    .map(parseCard)
    .filter((card) => card !== null)
    .slice(0, MAX_CARDS)
}
