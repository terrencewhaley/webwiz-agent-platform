/**
 * Talks to the Web Wiz API from a visitor's browser.
 *
 * Rules this file follows because it runs on OTHER PEOPLE'S websites:
 *  - No cookies or credentials are ever sent (`credentials: 'omit'`). The API doesn't need
 *    them, and a widget that sent cookies could leak the host site's session.
 *  - Every request has a timeout, so a stalled server can't leave the chat hanging.
 *  - The server's error text is never shown to visitors. Errors are mapped to a small set of
 *    kinds, and the widget shows its own friendly wording for each.
 *  - Responses are checked at runtime (not just typed), because a wrong or hijacked response
 *    must not be trusted just because TypeScript says it has the right shape.
 */

import { parseCards, type AnswerCard } from './cards'

export interface WidgetConfig {
  business_name: string
  welcome_message: string
  theme_color: string
  /** The client chose to offer a microphone button. */
  voice_enabled: boolean
  /** The client's own tap-to-ask questions (up to 3). Empty means the built-in ones. */
  starter_prompts: string[]
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatReply {
  reply: string
  lead_captured: boolean
  /** Things to tap under the reply. Left out when there are none. */
  cards?: AnswerCard[]
}

export type ApiErrorKind =
  | 'rate_limited' // too many messages in a minute: wait and retry
  | 'limit_reached' // the business has used its monthly allowance
  | 'forbidden' // this website isn't on the business's allowed list
  | 'not_found' // unknown (or switched-off) assistant
  | 'invalid' // the server rejected the message
  | 'unavailable' // server or AI provider trouble
  | 'network' // couldn't reach the server at all
  | 'timeout'

export class ApiError extends Error {
  constructor(
    readonly kind: ApiErrorKind,
    readonly retryAfterSeconds?: number,
  ) {
    super(kind)
    this.name = 'ApiError'
  }
}

/** What to tell the visitor for each kind of failure. */
export const FRIENDLY_MESSAGES: Record<ApiErrorKind, string> = {
  rate_limited: "You're sending messages very quickly. Please wait a moment and try again.",
  limit_reached: "This assistant isn't available right now. Please contact the business directly.",
  forbidden: "This assistant isn't available on this website.",
  not_found: "This assistant isn't available right now.",
  invalid: "That message couldn't be sent. Try shortening it.",
  unavailable: 'Something went wrong on our side. Please try again in a moment.',
  network: "Couldn't reach the assistant. Check your connection and try again.",
  timeout: 'The assistant is taking too long to answer. Please try again.',
}

export const CONFIG_TIMEOUT_MS = 10_000
export const CHAT_TIMEOUT_MS = 60_000

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

const MAX_STARTERS = 3
const MAX_STARTER_LENGTH = 60 // same limits as the server; counted in characters, so an emoji is one

/** The usable starter questions. Anything odd is dropped (never an error): the built-ins fill in. */
export function parseStarters(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value
    .filter((item): item is string => typeof item === 'string' && item.trim() !== '' && [...item].length <= MAX_STARTER_LENGTH)
    .map((item) => item.trim())
    .slice(0, MAX_STARTERS)
}

export function parseWidgetConfig(value: unknown): WidgetConfig {
  if (
    !isRecord(value) ||
    typeof value.business_name !== 'string' ||
    typeof value.welcome_message !== 'string' ||
    typeof value.theme_color !== 'string'
  ) {
    throw new ApiError('unavailable')
  }
  return {
    business_name: value.business_name,
    welcome_message: value.welcome_message,
    theme_color: value.theme_color,
    voice_enabled: value.voice_enabled === true, // anything else, or missing, means off
    starter_prompts: parseStarters(value.starter_prompts),
  }
}

export function parseChatReply(value: unknown): ChatReply {
  if (!isRecord(value) || typeof value.reply !== 'string' || typeof value.lead_captured !== 'boolean') {
    throw new ApiError('unavailable')
  }
  const cards = parseCards(value.cards)
  return { reply: value.reply, lead_captured: value.lead_captured, ...(cards.length > 0 && { cards }) }
}

/** Only plain http(s) base URLs are accepted; the trailing slash is dropped. */
export function normalizeApiBase(base: string): string {
  let url: URL
  try {
    url = new URL(base)
  } catch {
    throw new Error(`Invalid API address: ${base}`)
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new Error(`API address must be http(s): ${base}`)
  }
  return url.origin + url.pathname.replace(/\/+$/, '')
}

function errorFromStatus(response: Response): ApiError {
  const { status } = response
  if (status === 429) {
    // The per-visitor rate limit sends Retry-After; the monthly allowance does not.
    const retry = Number.parseInt(response.headers.get('retry-after') ?? '', 10)
    return Number.isFinite(retry) ? new ApiError('rate_limited', retry) : new ApiError('limit_reached')
  }
  if (status === 403) return new ApiError('forbidden')
  if (status === 404) return new ApiError('not_found')
  if (status === 422) return new ApiError('invalid')
  return new ApiError('unavailable')
}

export interface Api {
  getConfig(tenant: string, signal?: AbortSignal): Promise<WidgetConfig>
  sendChat(tenant: string, messages: ChatMessage[], signal?: AbortSignal): Promise<ChatReply>
}

export function createApi(apiBase: string, fetchImpl: typeof fetch = (...args) => fetch(...args)): Api {
  const base = normalizeApiBase(apiBase)

  async function request(
    path: string,
    init: { method: 'GET' | 'POST'; body?: unknown },
    timeoutMs: number,
    outerSignal?: AbortSignal,
  ): Promise<unknown> {
    const controller = new AbortController()
    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, timeoutMs)
    const onOuterAbort = () => controller.abort()
    outerSignal?.addEventListener('abort', onOuterAbort)

    try {
      const response = await fetchImpl(`${base}${path}`, {
        method: init.method,
        headers: init.body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
        credentials: 'omit',
        mode: 'cors',
        cache: 'no-store',
        signal: controller.signal,
      })
      if (!response.ok) throw errorFromStatus(response)
      try {
        return await response.json()
      } catch {
        throw new ApiError('unavailable')
      }
    } catch (error) {
      if (error instanceof ApiError) throw error
      if (timedOut) throw new ApiError('timeout')
      if (outerSignal?.aborted) throw error // the caller cancelled (e.g. the widget was removed)
      throw new ApiError('network')
    } finally {
      clearTimeout(timer)
      outerSignal?.removeEventListener('abort', onOuterAbort)
    }
  }

  return {
    async getConfig(tenant, signal) {
      const data = await request(
        `/v1/widget/config/${encodeURIComponent(tenant)}`,
        { method: 'GET' },
        CONFIG_TIMEOUT_MS,
        signal,
      )
      return parseWidgetConfig(data)
    },
    async sendChat(tenant, messages, signal) {
      const data = await request(
        '/v1/chat',
        { method: 'POST', body: { tenant_slug: tenant, messages } },
        CHAT_TIMEOUT_MS,
        signal,
      )
      return parseChatReply(data)
    },
  }
}
