import { lazy, Suspense, useCallback, useState, type FormEvent } from 'react'
import { Button, TextInput } from './ui'

// three.js is large, so it only downloads on this screen, and only after the form is usable.
const Backdrop3D = lazy(() => import('./Backdrop3D'))

export function LoginScreen({ onLogin }: { onLogin: (key: string) => Promise<string | null> }) {
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [has3D, setHas3D] = useState(true)
  const noWebGL = useCallback(() => setHas3D(false), [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!key.trim()) return
    setBusy(true)
    setError(await onLogin(key.trim()))
    setBusy(false)
  }

  return (
    <main className="relative grid min-h-screen place-items-center overflow-hidden px-5">
      {/* The plain gradient is always there; the 3D scene is a bonus on top of it. */}
      <div
        aria-hidden="true"
        className="absolute inset-0"
        style={{ background: 'radial-gradient(60% 50% at 50% 40%, color-mix(in oklch, var(--accent) 14%, var(--bg)), var(--bg))' }}
      />
      {has3D && (
        <Suspense fallback={null}>
          <Backdrop3D onUnavailable={noWebGL} />
        </Suspense>
      )}

      <form
        onSubmit={submit}
        className="relative w-full max-w-sm space-y-5 rounded-2xl border border-line-2 p-7 shadow-2xl backdrop-blur"
        style={{ background: 'color-mix(in oklch, var(--bg-2) 82%, transparent)' }}
      >
        <div>
          <p className="caption">The Web Wiz</p>
          <h1 className="display mt-1 text-5xl">
            Admin <em className="text-accent">console</em>
          </h1>
        </div>
        <TextInput
          label="Admin key"
          type="password"
          autoComplete="current-password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          error={error}
          hint="Kept in this browser tab only, and forgotten when you close it."
          autoFocus
        />
        <Button type="submit" variant="primary" busy={busy} className="w-full">
          Unlock
        </Button>
      </form>
    </main>
  )
}
