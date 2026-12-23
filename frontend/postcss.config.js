import autoprefixer from 'autoprefixer'
import tailwindcss from 'tailwindcss'

/**
 * Turns every `rem` into pixels (1rem = 16px).
 *
 * `rem` means "relative to the HOST PAGE's root font size", and plenty of sites change it
 * (the common `html { font-size: 62.5% }` makes 1rem = 10px). Tailwind is written in rem, so
 * without this the widget would shrink or balloon depending on whose website it sits on.
 */
const remToPx = () => ({
  postcssPlugin: 'rem-to-px',
  Declaration(decl) {
    if (decl.value.includes('rem')) {
      decl.value = decl.value.replace(/(-?\d*\.?\d+)rem/g, (_, n) => `${parseFloat(n) * 16}px`)
    }
  },
})
remToPx.postcss = true

export default { plugins: [tailwindcss, autoprefixer, remToPx()] }
