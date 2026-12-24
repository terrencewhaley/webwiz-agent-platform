/** Inline icons: the widget may not load anything from outside, and emoji look different everywhere. */
const PATHS = {
  close: 'M5 9l7 7 7-7',
  restart: 'M5 12a7 7 0 1 0 2.3-5.2M7 3v4h4',
  send: 'M12 19V5M5.5 11.5L12 5l6.5 6.5',
  mic: 'M12 3a3.5 3.5 0 0 1 3.5 3.5v5a3.5 3.5 0 0 1-7 0v-5A3.5 3.5 0 0 1 12 3zM5 11.5a7 7 0 0 0 14 0M12 18.5V21',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7.5V12l3 2',
  tag: 'M3.5 12.5V4.5a1 1 0 0 1 1-1h8L21 12l-9 9zM8 8h.01',
  calendar: 'M4 6.5h16v13H4zM4 10.5h16M8.5 3.5v4M15.5 3.5v4',
  chat: 'M4 5h16v11H10l-5 4v-4H4z',
  open: 'M9 5H5v14h14v-4M13 4.5h6.5V11M19.5 4.5L11 13',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={PATHS[name]} />
    </svg>
  )
}
