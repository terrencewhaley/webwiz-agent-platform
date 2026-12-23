import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from 'react'

const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

// ---- Buttons ---------------------------------------------------------------------------

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-accent text-accent-ink hover:brightness-110',
  secondary: 'border border-line text-ink hover:bg-bg-2',
  ghost: 'text-ink-2 hover:bg-bg-2 hover:text-ink',
  danger: 'border border-bad text-bad hover:bg-bg-2',
}

export function Button({
  variant = 'secondary',
  busy = false,
  className,
  children,
  disabled,
  type = 'button',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cx(
        'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50',
        VARIANTS[variant],
        className,
      )}
      {...props}
    >
      {busy && <Spinner />}
      {children}
    </button>
  )
}

/** Two clicks for anything destructive: the first arms it, the second confirms. */
export function ConfirmButton({ label, confirmLabel = 'Click again to confirm', onConfirm, busy }: {
  label: string
  confirmLabel?: string
  onConfirm: () => void
  busy?: boolean
}) {
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    if (!armed) return
    const timer = setTimeout(() => setArmed(false), 4000)
    return () => clearTimeout(timer)
  }, [armed])
  return (
    <Button
      variant={armed ? 'danger' : 'ghost'}
      busy={busy}
      onClick={() => {
        if (armed) {
          setArmed(false)
          onConfirm()
        } else {
          setArmed(true)
        }
      }}
    >
      {armed ? confirmLabel : label}
    </Button>
  )
}

export function Spinner() {
  return <span aria-hidden="true" className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
}

// ---- Layout pieces -----------------------------------------------------------------------

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx('rounded-xl border border-line-2 bg-bg-2 p-5', className)}>{children}</div>
}

export function Badge({ tone = 'neutral', children }: { tone?: 'neutral' | 'good' | 'warn' | 'bad' | 'accent'; children: ReactNode }) {
  const tones = {
    neutral: 'border border-line text-ink-2',
    good: 'tint-good',
    warn: 'tint-warn',
    bad: 'tint-bad',
    accent: 'tint-accent',
  }
  return <span className={cx('caption inline-flex items-center rounded-full px-2.5 py-0.5', tones[tone])}>{children}</span>
}

export function ProgressBar({ value, max, label }: { value: number; max: number; label: string }) {
  const ratio = max > 0 ? Math.min(value / max, 1) : 0
  const tone = value >= max && max > 0 ? 'var(--bad)' : ratio >= 0.8 ? 'var(--warn)' : 'var(--accent)'
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={Math.min(value, max)}
      className="h-1.5 w-full overflow-hidden rounded-full bg-line-2"
    >
      <div className="h-full rounded-full transition-all" style={{ width: `${ratio * 100}%`, background: tone }} />
    </div>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-line px-6 py-10 text-center">
      <p className="display text-2xl">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-ink-2">{children}</div>}
    </div>
  )
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="tint-bad flex items-center justify-between gap-4 rounded-lg px-4 py-3 text-sm">
      <span>{message}</span>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export function PageLoading({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="caption flex items-center gap-2 py-10">
      <Spinner /> {label}…
    </div>
  )
}

// ---- Form fields -------------------------------------------------------------------------

const FIELD =
  'w-full rounded-lg border border-line bg-bg px-3 py-2 text-ink placeholder:text-ink-3 focus:border-accent disabled:opacity-60'

function FieldShell({ id, label, hint, error, children }: { id: string; label: string; hint?: string; error?: string | null; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="caption block">
        {label}
      </label>
      {children}
      {hint && !error && <p className="text-xs text-ink-3">{hint}</p>}
      {error && (
        <p role="alert" className="text-xs text-bad">
          {error}
        </p>
      )}
    </div>
  )
}

export function TextInput({ label, hint, error, className, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string; error?: string | null }) {
  const id = useId()
  return (
    <FieldShell id={id} label={label} hint={hint} error={error}>
      <input id={id} aria-invalid={error ? true : undefined} className={cx(FIELD, className)} {...props} />
    </FieldShell>
  )
}

export function TextArea({ label, hint, error, className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hint?: string; error?: string | null }) {
  const id = useId()
  return (
    <FieldShell id={id} label={label} hint={hint} error={error}>
      <textarea id={id} aria-invalid={error ? true : undefined} className={cx(FIELD, 'min-h-24 resize-y', className)} {...props} />
    </FieldShell>
  )
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (next: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx('relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-50', checked ? 'bg-accent' : 'bg-line')}
    >
      <span className={cx('absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white transition-transform', checked && 'translate-x-5')} />
    </button>
  )
}

// ---- Notifications -----------------------------------------------------------------------

export type Tone = 'good' | 'bad' | 'neutral'
interface ToastItem {
  id: number
  message: string
  tone: Tone
}

const NotifyContext = createContext<(message: string, tone?: Tone) => void>(() => {})
export const useNotify = () => useContext(NotifyContext)

export function NotifyProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextId = useRef(1)

  function notify(message: string, tone: Tone = 'good') {
    const id = nextId.current++
    setToasts((current) => [...current, { id, message, tone }])
    setTimeout(() => setToasts((current) => current.filter((t) => t.id !== id)), 4500)
  }

  return (
    <NotifyContext.Provider value={notify}>
      {children}
      <div role="status" aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-50 flex max-w-sm flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} className={cx('pointer-events-auto rounded-lg border px-4 py-3 text-sm shadow-lg', t.tone === 'bad' ? 'border-bad bg-bg text-bad' : 'border-line bg-bg-2 text-ink')}>
            {t.message}
          </div>
        ))}
      </div>
    </NotifyContext.Provider>
  )
}
