import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, type Api, type ChatMessage } from './api'
import { MAX_HISTORY, MAX_MESSAGE_LENGTH, toApiMessages, useChat, type ChatController } from './useChat'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

let root: Root | undefined
afterEach(() => {
  if (root) act(() => root!.unmount())
  root = undefined
})

function setup(sendChat: Api['sendChat']) {
  const api: Api = { getConfig: vi.fn(), sendChat }
  const state: { chat?: ChatController } = {}
  function Probe() {
    state.chat = useChat(api, 'acme', 'Welcome to Acme!')
    return null
  }
  root = createRoot(document.createElement('div'))
  act(() => root!.render(<Probe />))
  return { chat: () => state.chat!, api }
}

const reply = (text: string, lead = false) => Promise.resolve({ reply: text, lead_captured: lead })
const roles = (c: ChatController) => c.messages.map((m) => m.role)

describe('useChat', () => {
  it('starts with the business greeting', () => {
    const { chat } = setup(vi.fn())
    expect(chat().messages).toEqual([{ id: 0, role: 'assistant', content: 'Welcome to Acme!' }])
    expect(chat().status).toBe('idle')
  })

  it('sends a message and shows the reply', async () => {
    const sendChat = vi.fn<Api['sendChat']>().mockImplementation(() => reply('We open at 9.'))
    const { chat } = setup(sendChat)
    await act(() => chat().send('  When do you open?  '))

    expect(roles(chat())).toEqual(['assistant', 'user', 'assistant'])
    expect(chat().messages[1]!.content).toBe('When do you open?') // trimmed
    expect(chat().messages[2]!.content).toBe('We open at 9.')
    expect(chat().status).toBe('idle')

    const [tenant, sent] = sendChat.mock.calls[0]!
    expect(tenant).toBe('acme')
    expect(sent).toEqual([
      { role: 'assistant', content: 'Welcome to Acme!' },
      { role: 'user', content: 'When do you open?' },
    ]) // plain role/content only: no ids leak to the server
  })

  it('keeps the cards on the reply, but never sends them back to the server', async () => {
    const cards = [{ type: 'contact' as const }]
    const sendChat = vi
      .fn<Api['sendChat']>()
      .mockResolvedValueOnce({ reply: 'Leave your details.', lead_captured: false, cards })
      .mockImplementation(() => reply('Thanks!'))
    const { chat } = setup(sendChat)
    await act(() => chat().send('Call me'))
    expect(chat().messages[2]!.cards).toEqual(cards)

    await act(() => chat().send('Sam, 555 123 4567'))
    expect(sendChat.mock.calls[1]![1][2]).toEqual({ role: 'assistant', content: 'Leave your details.' })
    expect(chat().messages[4]).not.toHaveProperty('cards')
  })

  it('ignores empty messages', async () => {
    const sendChat = vi.fn<Api['sendChat']>()
    const { chat } = setup(sendChat)
    await act(() => chat().send('   '))
    expect(sendChat).not.toHaveBeenCalled()
    expect(chat().messages).toHaveLength(1)
  })

  it('refuses a message the server would reject, without calling it', async () => {
    const sendChat = vi.fn<Api['sendChat']>()
    const { chat } = setup(sendChat)
    await act(() => chat().send('x'.repeat(MAX_MESSAGE_LENGTH + 1)))
    expect(sendChat).not.toHaveBeenCalled()
    expect(chat().error?.kind).toBe('invalid')
    expect(chat().messages).toHaveLength(1)
  })

  it('does not start a second request while one is in flight', async () => {
    let finish!: (value: { reply: string; lead_captured: boolean }) => void
    const sendChat = vi.fn<Api['sendChat']>().mockImplementation(() => new Promise((resolve) => (finish = resolve)))
    const { chat } = setup(sendChat)

    await act(async () => {
      void chat().send('first')
    })
    expect(chat().status).toBe('sending')
    await act(() => chat().send('second'))
    expect(sendChat).toHaveBeenCalledTimes(1)
    expect(chat().messages.filter((m) => m.role === 'user')).toHaveLength(1)

    await act(async () => finish({ reply: 'ok', lead_captured: false }))
    expect(chat().status).toBe('idle')
  })

  it('shows friendly wording on failure, then retries without duplicating the message', async () => {
    const sendChat = vi
      .fn<Api['sendChat']>()
      .mockRejectedValueOnce(new ApiError('unavailable'))
      .mockImplementation(() => reply('Back again!'))
    const { chat } = setup(sendChat)

    await act(() => chat().send('Hello?'))
    expect(chat().status).toBe('error')
    expect(chat().error?.kind).toBe('unavailable')
    expect(chat().error?.message).toMatch(/something went wrong/i) // our words, not the server's
    expect(roles(chat())).toEqual(['assistant', 'user']) // the question stays on screen

    await act(() => chat().retry())
    expect(chat().status).toBe('idle')
    expect(chat().error).toBeNull()
    expect(roles(chat())).toEqual(['assistant', 'user', 'assistant']) // not a second 'user'
    expect(sendChat).toHaveBeenCalledTimes(2)
  })

  it('tells the visitor how long to wait when rate limited', async () => {
    const { chat } = setup(vi.fn<Api['sendChat']>().mockRejectedValue(new ApiError('rate_limited', 23)))
    await act(() => chat().send('Hi'))
    expect(chat().error).toMatchObject({ kind: 'rate_limited', retryAfterSeconds: 23 })
  })

  it('treats a surprise (non-API) error as "unavailable"', async () => {
    const { chat } = setup(vi.fn<Api['sendChat']>().mockRejectedValue(new Error('boom')))
    await act(() => chat().send('Hi'))
    expect(chat().error?.kind).toBe('unavailable')
  })

  it('remembers when the assistant captured a lead', async () => {
    const { chat } = setup(vi.fn<Api['sendChat']>().mockImplementation(() => reply('Thanks!', true)))
    await act(() => chat().send("I'm Sam, sam@example.com"))
    expect(chat().leadCaptured).toBe(true)
  })

  it('only sends the most recent messages the server accepts', async () => {
    const sendChat = vi.fn<Api['sendChat']>().mockImplementation(() => reply('ok'))
    const { chat } = setup(sendChat)
    for (let i = 0; i < 20; i++) await act(() => chat().send(`message ${i}`))

    const lastSent = sendChat.mock.calls.at(-1)![1]
    expect(chat().messages.length).toBeGreaterThan(MAX_HISTORY)
    expect(lastSent).toHaveLength(MAX_HISTORY)
    expect(lastSent.at(-1)).toEqual({ role: 'user', content: 'message 19' })
  })

  it('starts over on reset', async () => {
    const { chat } = setup(vi.fn<Api['sendChat']>().mockImplementation(() => reply('Thanks!', true)))
    await act(() => chat().send('Hi'))
    act(() => chat().reset())
    expect(chat().messages).toHaveLength(1)
    expect(chat().leadCaptured).toBe(false)
    expect(chat().status).toBe('idle')
  })

  it('cancels an in-flight request when the widget is removed', async () => {
    let signal: AbortSignal | undefined
    const sendChat = vi.fn<Api['sendChat']>().mockImplementation((_t, _m, s) => {
      signal = s
      return new Promise(() => {})
    })
    const { chat } = setup(sendChat)
    await act(async () => {
      void chat().send('Hi')
    })
    act(() => root!.unmount())
    root = undefined
    expect(signal?.aborted).toBe(true)
  })
})

describe('toApiMessages', () => {
  it('drops ids and keeps only the newest messages', () => {
    const many = Array.from({ length: 40 }, (_, i) => ({
      id: i,
      role: (i % 2 ? 'assistant' : 'user') as ChatMessage['role'],
      content: `m${i}`,
    }))
    const out = toApiMessages(many)
    expect(out).toHaveLength(MAX_HISTORY)
    expect(out[0]).toEqual({ role: 'user', content: 'm10' })
    expect(Object.keys(out[0]!)).toEqual(['role', 'content'])
  })
})
