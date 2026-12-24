import type { IconName } from './icons'

/** The questions on the chat's opening screen that a visitor can tap instead of typing. */
export type Starter = { text: string; icon: IconName; look: string }

const LOOKS = ['bg-bright text-surface', 'bg-card text-surface', 'bg-accent text-on-accent'] as const
export const MAX_STARTERS = 3

const DEFAULT_STARTERS: Starter[] = [
  { text: 'What are your hours?', icon: 'clock', look: LOOKS[0] },
  { text: 'What do you charge?', icon: 'tag', look: LOOKS[1] },
  { text: 'Can I book a time?', icon: 'calendar', look: LOOKS[2] },
]

/** The client's own questions if they set any (with a neutral icon, since we can't know the topic), else ours. */
export function startersFor(prompts: string[]): Starter[] {
  if (prompts.length === 0) return DEFAULT_STARTERS
  return prompts.slice(0, MAX_STARTERS).map((text, i) => ({ text, icon: 'chat', look: LOOKS[i] ?? LOOKS[0] }))
}
