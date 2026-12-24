import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MAX_MESSAGE_LENGTH } from './useChat'
import { STOP_TIMEOUT_MS, useVoice } from './useVoice'
import type { VoiceController } from './voice'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

/** Stands in for the browser's speech recognition; the test decides what it "hears". */
class FakeRecognition {
  static all: FakeRecognition[] = []
  lang = ''
  continuous = true
  interimResults = false
  onresult: ((event: unknown) => void) | null = null
  onerror: ((event: unknown) => void) | null = null
  onend: (() => void) | null = null
  start = vi.fn()
  stop = vi.fn()
  abort = vi.fn()
  constructor() {
    FakeRecognition.all.push(this)
  }
  hears(...parts: string[]) {
    act(() => this.onresult?.({ results: parts.map((transcript) => [{ transcript }]) }))
  }
  ends() {
    act(() => this.onend?.())
  }
  fails(error: string) {
    act(() => this.onerror?.({ error }))
  }
}

let root: Root | undefined
let voice: VoiceController | undefined
const onHeard = vi.fn()
const mic = () => FakeRecognition.all.at(-1)!

function setup(enabled = true) {
  function Probe() {
    voice = useVoice(enabled, onHeard)
    return null
  }
  root = createRoot(document.createElement('div'))
  act(() => root!.render(<Probe />))
}
const start = () => act(() => voice!.start())

beforeEach(() => {
  FakeRecognition.all = []
  onHeard.mockReset()
  vi.stubGlobal('webkitSpeechRecognition', FakeRecognition)
})
afterEach(() => {
  if (root) act(() => root!.unmount())
  root = undefined
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('when there is a microphone button', () => {
  it('only if the client switched it on AND the browser can do it', () => {
    setup(false)
    expect(voice).toBeUndefined()
    act(() => root!.unmount())
    setup(true)
    expect(voice).toBeDefined()
    act(() => root!.unmount())
    vi.stubGlobal('webkitSpeechRecognition', undefined)
    setup(true)
    expect(voice).toBeUndefined()
  })

  it('never on a page that is not secure', () => {
    vi.stubGlobal('isSecureContext', false)
    setup()
    expect(voice).toBeUndefined()
  })

  it('does not touch the microphone until it is pressed', () => {
    setup()
    expect(FakeRecognition.all).toHaveLength(0)
  })
})

describe('listening', () => {
  it('starts during the tap itself and shows words as they are heard', () => {
    setup()
    act(() => {
      voice!.start()
      expect(mic().start).toHaveBeenCalledTimes(1) // already, not later: browsers insist on this
    })
    expect(voice!.status).toBe('listening')
    mic().hears('two sour')
    expect(voice!.transcript).toBe('two sour')
    mic().hears('two sourdough', ' and one rye')
    expect(voice!.transcript).toBe('two sourdough and one rye')
  })

  it('a second press does not start a second microphone', () => {
    setup()
    start()
    start()
    expect(FakeRecognition.all).toHaveLength(1)
  })

  it('"done" waits for the last words, returns them once, and does not also auto-send', async () => {
    setup()
    start()
    mic().hears('one')
    let first!: Promise<string>
    let second!: Promise<string>
    act(() => {
      first = voice!.stop()
      second = voice!.stop()
    })
    mic().hears('one rye')
    mic().ends()
    expect(await first).toBe('one rye')
    expect(await second).toBe('')
    expect(onHeard).not.toHaveBeenCalled()
    expect(voice!.status).toBe('idle')
  })

  it('"done" still works if the browser never confirms', async () => {
    vi.useFakeTimers()
    setup()
    start()
    mic().hears('hello')
    let result!: Promise<string>
    act(() => void (result = voice!.stop()))
    await act(() => vi.advanceTimersByTimeAsync(STOP_TIMEOUT_MS))
    expect(await result).toBe('hello')
    expect(mic().abort).toHaveBeenCalled()
  })

  it('sends by itself after a pause', () => {
    setup()
    start()
    mic().hears(' What are your hours? ')
    mic().ends()
    expect(onHeard).toHaveBeenCalledExactlyOnceWith('What are your hours?')
    expect(voice!.error).toBeNull()
  })

  it('silence sends nothing and says so', () => {
    setup()
    start()
    mic().ends()
    expect(onHeard).not.toHaveBeenCalled()
    expect(voice!).toMatchObject({ status: 'idle', error: expect.stringMatching(/didn't hear/i) })
  })

  it('never hands over more than the server accepts', () => {
    setup()
    start()
    mic().hears('x'.repeat(MAX_MESSAGE_LENGTH + 50))
    mic().ends()
    expect(onHeard.mock.calls[0]![0]).toHaveLength(MAX_MESSAGE_LENGTH)
  })
})

describe('stopping early', () => {
  it('cancel releases the microphone, sends nothing, and ignores late words', () => {
    setup()
    start()
    const used = mic()
    used.hears('never mind')
    act(() => voice!.cancel())
    expect(used.abort).toHaveBeenCalled()
    used.hears('late')
    used.ends()
    expect(onHeard).not.toHaveBeenCalled()
    expect(voice!).toMatchObject({ status: 'idle', transcript: '', error: null })
  })

  it('cancelling while "done" is still waiting sends nothing', async () => {
    setup()
    start()
    mic().hears('secret')
    let result!: Promise<string>
    act(() => void (result = voice!.stop()))
    act(() => voice!.cancel())
    expect(await result).toBe('')
  })

  it('removing the widget releases the microphone', () => {
    setup()
    start()
    act(() => root!.unmount())
    root = undefined
    expect(mic().abort).toHaveBeenCalled()
  })
})

describe('problems', () => {
  it.each([
    ['not-allowed', /blocked/i],
    ['service-not-allowed', /isn't available in this browser/i],
    ['audio-capture', /couldn't find a microphone/i],
    ['no-speech', /didn't hear/i],
    ['network', /check your connection/i],
    ['something-new', /isn't working right now/i],
  ])('%s is explained, nothing is sent, and it does not retry by itself', (code, wording) => {
    setup()
    start()
    mic().hears('half a sent')
    mic().fails(code)
    expect(voice!.error).toMatch(wording)
    expect(voice!.status).toBe('idle')
    expect(onHeard).not.toHaveBeenCalled()
    expect(FakeRecognition.all).toHaveLength(1)
  })

  it('trying again clears the old message', () => {
    setup()
    start()
    mic().fails('not-allowed')
    start()
    expect(voice!).toMatchObject({ status: 'listening', error: null })
  })

  it('a browser that refuses to start is explained', () => {
    vi.stubGlobal('webkitSpeechRecognition', class extends FakeRecognition {
      override start = vi.fn(() => {
        throw new Error('InvalidStateError')
      })
    })
    setup()
    start()
    expect(voice!).toMatchObject({ status: 'idle', error: expect.stringMatching(/isn't working/i) })
  })
})
