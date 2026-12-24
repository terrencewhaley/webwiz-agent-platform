import { sanitizeColor } from './color'

/**
 * Builds the widget's whole color scheme from ONE brand color.
 *
 * It works in OKLCH, a color space where "lightness" matches what people see. Keeping the brand's
 * hue and fixing the lightness means every client gets readable text, whatever color they pick.
 * It's calculated here rather than with CSS `oklch(from ...)` because visitors use old browsers too.
 */
export interface Palette {
  /** Very dark shade of the brand hue: the bar and panel background, and text on light cards. */
  surface: string
  /** Bright tint: main buttons and the listening screen. */
  bright: string
  /** Near-white tint: cards. */
  card: string
  /** Muted text on `surface`. */
  muted: string
}

type Rgb = [number, number, number]

const toLinear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
const toGamma = (c: number) => (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055)

function hueAndChroma(hex: string): { h: number; c: number } {
  const [r, g, b] = [1, 3, 5].map((i) => toLinear(Number.parseInt(hex.slice(i, i + 2), 16) / 255)) as Rgb
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  return { h: Math.atan2(bb, a), c: Math.hypot(a, bb) }
}

function linearRgb(L: number, c: number, h: number): Rgb {
  const a = c * Math.cos(h)
  const b = c * Math.sin(h)
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
}

/** The color as #rrggbb, with its strength reduced until a normal screen can show it. */
function toHex(L: number, chroma: number, h: number): string {
  let c = chroma
  let rgb = linearRgb(L, c, h)
  while (c > 0 && rgb.some((v) => v < -0.0005 || v > 1.0005)) {
    c = Math.max(0, c - 0.004)
    rgb = linearRgb(L, c, h)
  }
  const channel = (v: number) => Math.round(toGamma(Math.min(1, Math.max(0, v))) * 255).toString(16).padStart(2, '0')
  return `#${rgb.map(channel).join('')}`
}

export function buildPalette(brandColor: string): Palette {
  const { h, c } = hueAndChroma(sanitizeColor(brandColor))
  // Never stronger than the brand itself, so a grey brand stays grey.
  return {
    surface: toHex(0.21, Math.min(c, 0.045), h),
    bright: toHex(0.85, Math.min(c, 0.13), h),
    card: toHex(0.96, Math.min(c, 0.02), h),
    muted: toHex(0.82, Math.min(c, 0.02), h),
  }
}
