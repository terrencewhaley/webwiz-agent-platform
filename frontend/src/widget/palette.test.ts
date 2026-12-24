import { describe, expect, it } from 'vitest'
import { luminance } from './color'
import { buildPalette } from './palette'

const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}

// Every hue at three strengths, plus black, white, grey and real brand colors.
const BRANDS = ['#000000', '#ffffff', '#808080', '#ff5b2e', '#2563eb', '#f5c518', '#7a3e00']
for (let hue = 0; hue < 360; hue += 30) {
  for (const strength of [0.3, 0.7, 1]) {
    const f = (n: number) => {
      const k = (n + hue / 30) % 12
      const v = 0.5 - strength * 0.5 * Math.max(-1, Math.min(k - 3, 9 - k, 1))
      return Math.round(v * 255).toString(16).padStart(2, '0')
    }
    BRANDS.push(`#${f(0)}${f(8)}${f(4)}`)
  }
}

describe('buildPalette', () => {
  it.each(BRANDS)('keeps every text and background pair readable for %s', (brand) => {
    const p = buildPalette(brand)
    for (const color of Object.values(p)) expect(color).toMatch(/^#[0-9a-f]{6}$/)
    expect(contrast('#ffffff', p.surface)).toBeGreaterThan(7)
    expect(contrast(p.surface, p.bright)).toBeGreaterThan(7)
    expect(contrast(p.surface, p.card)).toBeGreaterThan(7)
    expect(contrast(p.muted, p.surface)).toBeGreaterThan(7)
    expect(contrast(p.bright, p.surface)).toBeGreaterThan(7)
  })

  it('falls back to the default color for anything that is not #rrggbb', () => {
    expect(buildPalette('red;} * {display:none')).toEqual(buildPalette('#2563eb'))
  })
})
