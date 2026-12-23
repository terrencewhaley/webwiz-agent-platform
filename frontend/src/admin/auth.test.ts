import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearKey, loadKey, loadMode, saveKey, saveMode } from './auth'

afterEach(() => {
  vi.restoreAllMocks()
  sessionStorage.clear()
  localStorage.clear()
})

describe('admin key storage', () => {
  it('keeps the key in sessionStorage (gone when the tab closes), never localStorage', () => {
    saveKey('abc')
    expect(loadKey()).toBe('abc')
    expect(sessionStorage.length).toBe(1)
    expect(localStorage.length).toBe(0)
    clearKey()
    expect(loadKey()).toBeNull()
  })

  it('keeps working when the browser refuses storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError')
    })
    expect(loadKey()).toBeNull()
    expect(() => saveKey('abc')).not.toThrow()
    expect(loadMode()).toBe('dark')
    expect(() => saveMode('light')).not.toThrow()
  })

  it('remembers the display mode and defaults to dark', () => {
    expect(loadMode()).toBe('dark')
    saveMode('light')
    expect(loadMode()).toBe('light')
  })
})
