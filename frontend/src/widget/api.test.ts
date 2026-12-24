import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  CHAT_TIMEOUT_MS,
  CONFIG_TIMEOUT_MS,
  createApi,
  normalizeApiBase,
  parseChatReply,
  parseWidgetConfig,
} from './api'

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' }, ...init })

const CONFIG = { business_name: 'Acme Dental', welcome_message: 'Hi!', theme_color: '#0f766e', voice_enabled: true, starter_prompts: [] }

function apiWith(fetchMock: ReturnType<typeof vi.fn>) {
  return createApi('https://api.example.com/', fetchMock as unknown as typeof fetch)
}

async function kindOf(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError)
    return error as ApiError
  }
  throw new Error('expected the call to fail')
}

afterEach(() => vi.useRealTimers())

describe('requests', () => {
  it('fetches the config from the right address, with no cookies', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(CONFIG))
    expect(await apiWith(fetchMock).getConfig('acme-dental')).toEqual(CONFIG)

    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('https://api.example.com/v1/widget/config/acme-dental')
    expect(init).toMatchObject({ method: 'GET', credentials: 'omit', mode: 'cors', cache: 'no-store' })
  })

  it('escapes the client name in the address', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(CONFIG))
    await apiWith(fetchMock).getConfig('a/b?c=d')
    expect(fetchMock.mock.calls[0]![0]).toBe('https://api.example.com/v1/widget/config/a%2Fb%3Fc%3Dd')
  })

  it('posts the conversation as JSON, with no cookies', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ reply: 'Hello!', lead_captured: false }))
    const messages = [{ role: 'user' as const, content: 'Hi' }]
    expect(await apiWith(fetchMock).sendChat('acme-dental', messages)).toEqual({ reply: 'Hello!', lead_captured: false })

    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('https://api.example.com/v1/chat')
    expect(init.credentials).toBe('omit')
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(JSON.parse(init.body)).toEqual({ tenant_slug: 'acme-dental', messages })
  })
})

describe('errors become a small set of kinds (never the server text)', () => {
  it.each([
    [403, 'forbidden'],
    [404, 'not_found'],
    [422, 'invalid'],
    [500, 'unavailable'],
    [502, 'unavailable'],
    [503, 'unavailable'],
  ])('status %i -> %s', async (status, kind) => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: 'secret server text' }, { status }))
    const error = await kindOf(apiWith(fetchMock).sendChat('acme', []))
    expect(error.kind).toBe(kind)
    expect(error.message).toBe(kind) // the server's own wording is dropped
  })

  it('429 with Retry-After is the per-minute limit, and says how long to wait', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({}, { status: 429, headers: { 'retry-after': '23' } }))
    const error = await kindOf(apiWith(fetchMock).sendChat('acme', []))
    expect(error).toMatchObject({ kind: 'rate_limited', retryAfterSeconds: 23 })
  })

  it('429 without Retry-After is the monthly allowance running out', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({}, { status: 429 }))
    expect((await kindOf(apiWith(fetchMock).sendChat('acme', []))).kind).toBe('limit_reached')
  })

  it('a dropped connection is a network error', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    expect((await kindOf(apiWith(fetchMock).sendChat('acme', []))).kind).toBe('network')
  })

  it('a reply that is not JSON is "unavailable"', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('<html>oops</html>', { status: 200 }))
    expect((await kindOf(apiWith(fetchMock).getConfig('acme'))).kind).toBe('unavailable')
  })

  it.each([
    [{}],
    [{ business_name: 'x' }],
    [{ business_name: 1, welcome_message: 'x', theme_color: '#000000' }],
    [null],
    ['text'],
  ])('a config with the wrong shape is rejected: %j', async (bad) => {
    const fetchMock = vi.fn().mockResolvedValue(json(bad))
    expect((await kindOf(apiWith(fetchMock).getConfig('acme'))).kind).toBe('unavailable')
  })

  it('the microphone is off unless the server clearly says it is on', () => {
    const { voice_enabled: _on, ...older } = CONFIG
    expect(parseWidgetConfig(CONFIG).voice_enabled).toBe(true)
    expect(parseWidgetConfig(older).voice_enabled).toBe(false)
    expect(parseWidgetConfig({ ...older, voice_enabled: 'yes' }).voice_enabled).toBe(false)
  })

  it('starter questions: kept when valid, and anything odd is dropped rather than an error', () => {
    const starters = (value: unknown) => parseWidgetConfig({ ...CONFIG, starter_prompts: value }).starter_prompts
    expect(starters(['Do you take walk-ins?', ' Where do I park? '])).toEqual(['Do you take walk-ins?', 'Where do I park?'])
    expect(starters(['a', 'b', 'c', 'd'])).toEqual(['a', 'b', 'c']) // at most 3
    expect(starters(['ok', '', '   ', 5, null, 'x'.repeat(61)])).toEqual(['ok']) // blanks, non-text and over-long are dropped
    expect(starters('Do you take walk-ins?')).toEqual([]) // not a list
    const { starter_prompts: _s, ...older } = CONFIG
    expect(parseWidgetConfig(older).starter_prompts).toEqual([]) // an older server that doesn't send them
  })

  it('a chat reply with the wrong shape is rejected', async () => {
    expect(() => parseChatReply({ reply: 'hi' })).toThrow(ApiError)
    expect(() => parseChatReply({ reply: 1, lead_captured: false })).toThrow(ApiError)
    expect(() => parseWidgetConfig(undefined)).toThrow(ApiError)
  })
})

describe('cards on a reply', () => {
  const parse = (cards: unknown) => parseChatReply({ reply: 'Hi', lead_captured: false, cards }).cards
  const choices = (option: object) => ({ type: 'choices', options: [option] })

  it('keeps every kind of valid card', () => {
    const order = { type: 'choices', quantity: true, options: [{ label: 'Rye', detail: 'Sliced', price: '$8', quantity: 1 }] }
    const times = { type: 'times', times: [{ day: 'Friday', time: '8:30am' }] }
    const link = { type: 'link', label: 'Book online', url: 'https://cal.com/acme' }
    expect(parse([order, times])).toEqual([order, times])
    expect(parse([{ type: 'contact' }, link])).toEqual([{ type: 'contact' }, link])
  })

  it('has no cards key when there are none', () => {
    for (const none of [undefined, null, [], 'text', {}]) {
      expect(parseChatReply({ reply: 'Hi', lead_captured: false, cards: none })).toEqual({ reply: 'Hi', lead_captured: false })
    }
  })

  it.each([
    ['an unknown type', { type: 'hologram' }],
    ['not an object', 'choices'],
    ['no options', { type: 'choices', options: [] }],
    ['options that are not a list', { type: 'choices', options: 'Rye' }],
    ['too many options', { type: 'choices', options: Array(9).fill({ label: 'Rye' }) }],
    ['one bad option', { type: 'choices', options: [{ label: 'Rye' }, { label: 5 }] }],
    ['a blank label', choices({ label: '  ' })],
    ['a long label', choices({ label: 'x'.repeat(81) })],
    ['a price that is not text', choices({ label: 'Rye', price: 8 })],
    ['a huge quantity', choices({ label: 'Rye', quantity: 21 })],
    ['a fractional quantity', choices({ label: 'Rye', quantity: 1.5 })],
    ['too many times', { type: 'times', times: Array(13).fill({ day: 'Fri', time: '9am' }) }],
    ['a time without a day', { type: 'times', times: [{ time: '9am' }] }],
    ['an http link', { type: 'link', label: 'Book', url: 'http://cal.com/acme' }],
    ['a javascript link', { type: 'link', label: 'Book', url: 'javascript:alert(1)' }],
  ])('drops a card with %s, but keeps the reply and the good card', (_why, bad) => {
    expect(parseChatReply({ reply: 'Hi', lead_captured: true, cards: [bad, { type: 'contact' }] })).toEqual({
      reply: 'Hi',
      lead_captured: true,
      cards: [{ type: 'contact' }],
    })
  })

  it('accepts the limits exactly, drops fields it does not know, and shows at most two cards', () => {
    const label = '🥐'.repeat(80) // 80 characters to the server, although JavaScript counts 160
    expect(parse([choices({ label, onclick: 'evil()' })])).toEqual([{ type: 'choices', quantity: false, options: [{ label }] }])
    expect(parse(Array(3).fill({ type: 'contact' }))).toHaveLength(2)
  })
})

describe('timeouts and cancelling', () => {
  function neverAnswers() {
    return vi.fn((_url: string, init: RequestInit) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
      }),
    )
  }

  it('gives up on a stalled config request', async () => {
    vi.useFakeTimers()
    const pending = kindOf(apiWith(neverAnswers()).getConfig('acme'))
    await vi.advanceTimersByTimeAsync(CONFIG_TIMEOUT_MS + 1)
    expect((await pending).kind).toBe('timeout')
  })

  it('gives up on a stalled chat request, but only after the longer chat timeout', async () => {
    vi.useFakeTimers()
    const pending = kindOf(apiWith(neverAnswers()).sendChat('acme', []))
    await vi.advanceTimersByTimeAsync(CONFIG_TIMEOUT_MS + 1)
    let settled = false
    void pending.then(() => (settled = true))
    await vi.advanceTimersByTimeAsync(0)
    expect(settled).toBe(false) // still waiting at the short timeout
    await vi.advanceTimersByTimeAsync(CHAT_TIMEOUT_MS)
    expect((await pending).kind).toBe('timeout')
  })

  it('passes a caller cancel through (and is not reported as a timeout)', async () => {
    const controller = new AbortController()
    const pending = apiWith(neverAnswers()).getConfig('acme', controller.signal)
    controller.abort()
    await expect(pending).rejects.not.toBeInstanceOf(ApiError)
  })
})

describe('normalizeApiBase', () => {
  it('drops trailing slashes', () => {
    expect(normalizeApiBase('https://api.example.com///')).toBe('https://api.example.com')
    expect(normalizeApiBase('http://localhost:8000/')).toBe('http://localhost:8000')
  })

  it.each(['javascript:alert(1)', 'data:text/html,hi', 'ftp://example.com', 'not a url', ''])('rejects %j', (bad) => {
    expect(() => normalizeApiBase(bad)).toThrow()
  })
})
