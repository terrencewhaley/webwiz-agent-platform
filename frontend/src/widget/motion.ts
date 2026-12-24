import { useLayoutEffect, useRef, type RefObject } from 'react'

/** Skips all scripted motion for visitors who asked for less, and where animation isn't supported. */
export function canAnimate(el: Element | null): el is HTMLElement {
  return (
    !!el &&
    typeof el.animate === 'function' &&
    !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  )
}

/** Smoothly changes the box's height whenever `key` changes. */
export function useSmoothHeight(ref: RefObject<HTMLElement | null>, key: string) {
  const last = useRef<{ key: string; height: number } | null>(null)
  const running = useRef<Animation | null>(null)

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const before = last.current
    // Start from the height on screen right now, even if an earlier change is still moving.
    const from = running.current?.playState === 'running' ? el.offsetHeight : before?.height
    running.current?.cancel()
    running.current = null
    const height = el.offsetHeight
    last.current = { key, height }
    if (!before || before.key === key || from === undefined || Math.abs(from - height) < 2 || !canAnimate(el)) return
    running.current = el.animate([{ height: `${from}px` }, { height: `${height}px` }], {
      duration: 380,
      easing: 'cubic-bezier(.2,.9,.3,1)',
    })
  }, [ref, key])
}

export const GROW_MS = 300

/**
 * The tapped button grows until it fills the box, `next` runs while everything is covered, then
 * the color lifts away to show the new step.
 */
export function growFrom(button: Element | null, box: HTMLElement | null, cover: HTMLElement | null, next: () => void) {
  if (!button || !box || !canAnimate(cover)) {
    next()
    return
  }
  const b = box.getBoundingClientRect()
  const t = button.getBoundingClientRect()
  const inset = [t.top - b.top, b.right - t.right, b.bottom - t.bottom, t.left - b.left]
    .map((n) => `${Math.max(0, n)}px`)
    .join(' ')
  const full = 'inset(0px 0px 0px 0px round 32px)'
  cover.style.background = getComputedStyle(button).backgroundColor
  cover.animate(
    [
      { clipPath: `inset(${inset} round 22px)`, opacity: 1, easing: 'cubic-bezier(.5,0,.2,1)' },
      { clipPath: full, opacity: 1, offset: 0.5 },
      { clipPath: full, opacity: 1, offset: 0.58, easing: 'ease-out' },
      { clipPath: full, opacity: 0 },
    ],
    { duration: 560 },
  )
  setTimeout(next, GROW_MS)
}
