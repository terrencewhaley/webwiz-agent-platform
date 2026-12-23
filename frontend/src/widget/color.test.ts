import { describe, expect, it } from 'vitest'
import { DEFAULT_ACCENT, luminance, readableTextColor, sanitizeColor } from './color'

describe('sanitizeColor', () => {
  it('accepts #rrggbb and lowercases it', () => {
    expect(sanitizeColor('#0F766E')).toBe('#0f766e')
  })

  it.each(['red', '#fff', '#12345g', '2563eb', '#2563eb;background:url(//evil.example)', 'url(javascript:alert(1))', '</style><script>', ''])(
    'falls back for %j',
    (bad) => {
      expect(sanitizeColor(bad)).toBe(DEFAULT_ACCENT)
    },
  )

  it('uses the fallback you give it', () => {
    expect(sanitizeColor('nope', '#000000')).toBe('#000000')
  })
})

describe('readableTextColor', () => {
  it('picks white on dark brand colors and dark text on light ones', () => {
    expect(readableTextColor('#0f766e')).toBe('#ffffff')
    expect(readableTextColor('#1e3a8a')).toBe('#ffffff')
    expect(readableTextColor('#fde68a')).toBe('#111827')
    expect(readableTextColor('#ffffff')).toBe('#111827')
  })

  it('luminance runs from 0 (black) to 1 (white)', () => {
    expect(luminance('#000000')).toBeCloseTo(0)
    expect(luminance('#ffffff')).toBeCloseTo(1)
  })
})
