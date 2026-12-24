import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChatWidget, type ChatWidgetProps } from './ChatWidget'
import type { AnswerCard } from './cards'
import type { UiMessage } from './useChat'
import type { VoiceController } from './voice'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const config = { business_name: 'Acme', welcome_message: 'Welcome!', theme_color: '#7a3e00', voice_enabled: true, starter_prompts: [] as string[] }
const greeting: UiMessage = { id: 0, role: 'assistant', content: 'Welcome!' }
let box: HTMLDivElement
let root: Root

function makeChat(over: Partial<ChatWidgetProps['chat']> = {}): ChatWidgetProps['chat'] {
  return { messages: [greeting], status: 'idle', error: null, leadCaptured: false, send: vi.fn(async () => {}), retry: vi.fn(async () => {}), reset: vi.fn(), ...over }
}
const makeVoice = (over: Partial<VoiceController> = {}): VoiceController => ({
  status: 'idle', transcript: '', error: null, start: vi.fn(), stop: vi.fn(async () => 'one rye please'), cancel: vi.fn(), ...over,
})
const render = (chat: ChatWidgetProps['chat'], voice?: VoiceController, over: Partial<typeof config> = {}) =>
  act(() => root.render(<ChatWidget config={{ ...config, ...over }} chat={chat} voice={voice} />))
const $ = (selector: string) => box.querySelector<HTMLElement>(selector)
const button = (name: string) => [...box.querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') ?? b.textContent ?? '').trim() === name)
const click = (el: HTMLElement | null | undefined) => act(async () => { el!.click() })
const type = (el: HTMLInputElement, value: string) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
})
const withCards = (...cards: AnswerCard[]) =>
  makeChat({ messages: [greeting, { id: 1, role: 'user', content: 'Hi' }, { id: 2, role: 'assistant', content: 'Here you go', cards }] })

beforeEach(() => {
  box = document.body.appendChild(document.createElement('div'))
  root = createRoot(box)
})
afterEach(() => {
  act(() => root.unmount())
  box.remove()
})

describe('ChatWidget', () => {
  it('opens on the greeting, and Escape closes it and returns focus to the bar', async () => {
    await render(makeChat())
    await click($('[data-ww=launcher]'))
    expect($('[data-ww=messages]')!.textContent).toContain('Welcome!')
    expect(document.activeElement).toBe($('[data-ww=input]'))
    act(() => { $('[data-ww=input]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })) })
    expect($('[data-ww=panel]')).toBeNull()
    expect(document.activeElement).toBe($('[data-ww=launcher]'))
  })

  it('sends a suggested question', async () => {
    const chat = makeChat()
    await render(chat)
    await click($('[data-ww=launcher]'))
    await click(button('What are your hours?'))
    expect(chat.send).toHaveBeenCalledWith('What are your hours?')
  })

  it("shows the client's own starter questions instead of ours, and tapping one sends it", async () => {
    const chat = makeChat()
    await render(chat, undefined, { starter_prompts: ['Do you take walk-ins?', 'Where do I park?'] })
    await click($('[data-ww=launcher]'))
    expect(button('What are your hours?')).toBeUndefined()
    expect(button('Do you take walk-ins?')).toBeDefined()
    expect(button('Where do I park?')).toBeDefined()
    await click(button('Where do I park?'))
    expect(chat.send).toHaveBeenCalledWith('Where do I park?')
  })

  it('starter questions are plain text, never HTML', async () => {
    await render(makeChat(), undefined, { starter_prompts: ['<img src=x onerror=alert(1)>'] })
    await click($('[data-ww=launcher]'))
    expect(box.querySelector('img')).toBeNull()
    expect(box.textContent).toContain('<img src=x onerror=alert(1)>')
  })

  it('offers "Try again" for a passing error, but not once the monthly limit is reached', async () => {
    const chat = makeChat({ status: 'error', error: { kind: 'network', message: 'Offline' } })
    await render(chat)
    await click($('[data-ww=launcher]'))
    await click(button('Try again'))
    expect(chat.retry).toHaveBeenCalled()
    await render(makeChat({ status: 'error', error: { kind: 'limit_reached', message: 'Not available' } }))
    expect(box.textContent).toContain('Not available')
    expect(button('Try again')).toBeUndefined()
    expect($('[data-ww=input]')).toBeNull()
  })

  it('shows replies as plain text, never as HTML', async () => {
    await render(makeChat({ messages: [greeting, { id: 1, role: 'user', content: 'x' }, { id: 2, role: 'assistant', content: '<img src=x onerror=alert(1)>' }] }))
    await click($('[data-ww=launcher]'))
    expect(box.querySelector('img')).toBeNull()
    expect(box.textContent).toContain('<img src=x onerror=alert(1)>')
  })
})

describe('cards', () => {
  it('turns chosen quantities into one chat message', async () => {
    const chat = withCards({ type: 'choices', quantity: true, options: [{ label: 'Sourdough', price: '$9' }, { label: 'Rye', price: '$8' }] })
    await render(chat)
    await click($('[data-ww=launcher]'))
    expect(button('Add an item to continue')!.disabled).toBe(true)
    await click(button('One more Sourdough'))
    await click(button('One more Sourdough'))
    await click(button('One more Rye'))
    await click(button('Continue'))
    expect(chat.send).toHaveBeenCalledWith('2 Sourdough, 1 Rye')
  })

  it('starts from amounts the visitor already asked for', async () => {
    const chat = withCards({ type: 'choices', quantity: true, options: [{ label: 'Sourdough' }, { label: 'Rye', quantity: 1 }] })
    await render(chat)
    await click($('[data-ww=launcher]'))
    await click(button('Continue'))
    expect(chat.send).toHaveBeenCalledWith('1 Rye')
  })

  it('sends a requested time', async () => {
    const chat = withCards({ type: 'times', times: [{ day: 'Friday', time: '8:30am' }] })
    await render(chat)
    await click($('[data-ww=launcher]'))
    await click(button('Friday 8:30am'))
    expect(chat.send).toHaveBeenCalledWith('Friday at 8:30am')
  })

  it('checks contact details before sending them', async () => {
    const chat = withCards({ type: 'contact' })
    await render(chat)
    await click($('[data-ww=launcher]'))
    const [name, contact] = [...$('[data-ww=cards]')!.querySelectorAll('input')] as [HTMLInputElement, HTMLInputElement]
    await type(name, 'Dana')
    await type(contact, '123')
    await click(button('Send my details'))
    expect(chat.send).not.toHaveBeenCalled()
    await type(contact, 'dana@example.com')
    await click(button('Send my details'))
    expect(chat.send).toHaveBeenCalledWith('My name is Dana. You can reach me at dana@example.com. Please have someone contact me.')
  })

  it.each(['javascript:alert(1)', 'data:text/html,hi', 'http://example.com', 'https://bank.com@evil.example'])('does not draw a link to %s', async (url) => {
    await render(withCards({ type: 'link', label: 'Book', url }))
    await click($('[data-ww=launcher]'))
    expect(box.querySelector('[data-ww=cards] a')).toBeNull()
  })

  it('draws an https link that opens in a new tab', async () => {
    await render(withCards({ type: 'link', label: 'Book', url: 'https://cal.com/acme' }))
    await click($('[data-ww=launcher]'))
    const link = box.querySelector<HTMLAnchorElement>('[data-ww=cards] a')!
    expect(link.href).toBe('https://cal.com/acme')
    expect(link.rel).toContain('noopener')
  })

  it('ignores a card type it does not know', async () => {
    await render(withCards({ type: 'hologram' } as unknown as AnswerCard))
    await click($('[data-ww=launcher]'))
    expect(box.textContent).toContain('Here you go')
  })
})

describe('voice', () => {
  it('has no mic buttons when voice is not available', async () => {
    await render(makeChat())
    expect(button('Talk to Acme')).toBeUndefined()
    await click($('[data-ww=launcher]'))
    expect(button('Talk instead')).toBeUndefined()
  })

  it('shows the words heard, then sends them', async () => {
    const chat = makeChat()
    const idle = makeVoice()
    await render(chat, idle)
    await click(button('Talk to Acme'))
    expect(idle.start).toHaveBeenCalled()
    const listening = makeVoice({ status: 'listening', transcript: 'one rye' })
    await render(chat, listening)
    expect(box.textContent).toContain('one rye')
    await click(button("I'm done talking"))
    expect(chat.send).toHaveBeenCalledWith('one rye please')
  })

  it('cannot start listening while a reply is on its way, or when the assistant is unavailable', async () => {
    const voice = makeVoice()
    await render(makeChat({ status: 'sending' }), voice)
    expect((button('Talk to Acme') as HTMLButtonElement).disabled).toBe(true) // the words would be lost
    await render(makeChat({ status: 'error', error: { kind: 'limit_reached', message: 'Not available' } }), voice)
    expect(button('Talk to Acme')).toBeUndefined()
  })

  it('tells the visitor their speech may go to an online service', async () => {
    await render(makeChat(), makeVoice({ status: 'listening' }))
    await click($('[data-ww=launcher]'))
    expect(box.textContent).toContain('may use an online service')
  })

  it('stops the microphone when the panel is closed', async () => {
    const voice = makeVoice({ status: 'listening' })
    await render(makeChat(), voice)
    await click($('[data-ww=launcher]'))
    await click(button('Close chat'))
    expect(voice.cancel).toHaveBeenCalled()
  })
})
