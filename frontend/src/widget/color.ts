export const DEFAULT_ACCENT = '#2563eb'

const HEX_COLOR = /^#[0-9a-fA-F]{6}$/

/**
 * The brand color comes from the server and ends up inside CSS. The server already only
 * accepts #rrggbb; checking again here means a wrong or tampered response can't smuggle
 * anything else into a style.
 */
export function sanitizeColor(value: string, fallback: string = DEFAULT_ACCENT): string {
  return HEX_COLOR.test(value) ? value.toLowerCase() : fallback
}

function channel(hex: string, start: number): number {
  const c = Number.parseInt(hex.slice(start, start + 2), 16) / 255
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

/** WCAG relative luminance of a #rrggbb color (0 = black, 1 = white). */
export function luminance(hex: string): number {
  return 0.2126 * channel(hex, 1) + 0.7152 * channel(hex, 3) + 0.0722 * channel(hex, 5)
}

/** White or near-black, whichever reads better on top of the given background color. */
export function readableTextColor(background: string): '#ffffff' | '#111827' {
  const l = luminance(background)
  const contrastWithWhite = 1.05 / (l + 0.05)
  const contrastWithDark = (l + 0.05) / (luminance('#111827') + 0.05)
  return contrastWithWhite >= contrastWithDark ? '#ffffff' : '#111827'
}
