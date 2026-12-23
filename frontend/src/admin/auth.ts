/**
 * The admin key lives in sessionStorage: it survives a page refresh but disappears when the
 * tab closes, and is never written to disk like localStorage. (The page also runs under a strict
 * Content-Security-Policy, which is what keeps injected script away from it.)
 * Every access is wrapped because browsers can refuse storage (private windows, blocked cookies).
 */
const KEY_NAME = 'ww-admin-key'
const MODE_NAME = 'ww-admin-mode'

export function loadKey(): string | null {
  try {
    return sessionStorage.getItem(KEY_NAME)
  } catch {
    return null
  }
}

export function saveKey(key: string): void {
  try {
    sessionStorage.setItem(KEY_NAME, key)
  } catch {
    /* the key just won't survive a refresh */
  }
}

export function clearKey(): void {
  try {
    sessionStorage.removeItem(KEY_NAME)
  } catch {
    /* nothing to clear */
  }
}

export type Mode = 'dark' | 'light'

export function loadMode(): Mode {
  try {
    return localStorage.getItem(MODE_NAME) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

export function saveMode(mode: Mode): void {
  try {
    localStorage.setItem(MODE_NAME, mode)
  } catch {
    /* keep going */
  }
}
