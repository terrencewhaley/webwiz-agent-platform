import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { HOST_RESET_CSS, HOST_TAG, mountWidget, type MountedWidget } from './mount'

let mounted: MountedWidget | undefined

beforeEach(() => {
  // Never touch the real network from these tests: the widget asks the API for its config on start.
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
})

afterEach(() => {
  mounted?.destroy()
  mounted = undefined
  vi.unstubAllGlobals()
  document.head.innerHTML = ''
})

const headStyleCount = () => document.head.querySelectorAll('style, link[rel=stylesheet]').length

describe('mountWidget', () => {
  it('puts a single custom element on <html>, not <body>', () => {
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    const hosts = document.documentElement.querySelectorAll(HOST_TAG)
    expect(hosts).toHaveLength(1)
    expect(hosts[0]!.parentElement).toBe(document.documentElement) // body transforms can't re-anchor it
    expect(HOST_TAG).toContain('-') // a valid custom-element name: generic `div` rules never match it
  })

  it('renders inside a shadow root', () => {
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    expect(mounted.host.shadowRoot).toBe(mounted.shadow)
    expect(mounted.shadow.mode).toBe('open')
    expect(mounted.shadow.querySelector('#ww-root')).not.toBeNull()
    expect(document.querySelector('#ww-root')).toBeNull() // not reachable from the host page's selectors
  })

  it('keeps its CSS inside the shadow root and adds nothing to the host page <head>', () => {
    const before = headStyleCount()
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    expect(headStyleCount()).toBe(before)
    expect(mounted.shadow.querySelectorAll('style')).toHaveLength(1)
  })

  it('resets the host element against hostile page CSS', () => {
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    const css = mounted.shadow.querySelector('style')!.textContent ?? ''
    expect(css.startsWith(HOST_RESET_CSS)).toBe(true)
    expect(HOST_RESET_CSS).toContain('all: initial !important')
    // Every declaration is !important, so the shadow root wins over the host page's own !important rules.
    const declarations = HOST_RESET_CSS.split('\n').filter((line) => /^\s+[a-z-]+:/.test(line))
    expect(declarations.length).toBeGreaterThan(5)
    for (const line of declarations) expect(line).toContain('!important')
  })

  it('never mounts twice, even if the script is included twice', () => {
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    const second = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    expect(second.host).toBe(mounted.host)
    expect(document.querySelectorAll(HOST_TAG)).toHaveLength(1)
  })

  it('removes everything when destroyed', () => {
    mounted = mountWidget({ tenant: 'acme', apiBase: 'http://localhost:8000' })
    mounted.destroy()
    mounted = undefined
    expect(document.querySelector(HOST_TAG)).toBeNull()
  })

  it.each(['javascript:alert(1)', 'data:text/html,hi', 'not a url', 'ftp://example.com'])(
    'refuses a bad API address (%s) before adding anything to the page',
    (bad) => {
      expect(() => mountWidget({ tenant: 'acme', apiBase: bad })).toThrow()
      expect(document.querySelector(HOST_TAG)).toBeNull()
    },
  )
})
