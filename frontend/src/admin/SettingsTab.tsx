import { useMemo, useState, type FormEvent } from 'react'
import { toTenantInput, type Tenant, type TenantInput } from './api'
import { sanitizeColor } from '../widget/color'
import { buildPalette } from '../widget/palette'
import { MAX_STARTERS as STARTER_LIMIT, startersFor } from '../widget/starters'
import { useAdmin } from './context'
import { formatInt, parseLines } from './format'
import { messageOf } from './hooks'
import { PLAN_PRESETS } from './plans'
import { Button, Card, ErrorNote, TextArea, TextInput, useNotify } from './ui'

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const COLOR = /^#[0-9a-fA-F]{6}$/
const ORIGIN = /^https?:\/\/[^/\s?#]+$/i

interface FormState {
  business_name: string
  alert_email: string
  alert_phone: string
  calendar_url: string
  system_prompt: string
  welcome_message: string
  theme_color: string
  voice_enabled: boolean
  starter_prompts: string
  allowed_origins: string
  monthly_reply_limit: string
}

function toForm(tenant: Tenant): FormState {
  return {
    business_name: tenant.business_name,
    alert_email: tenant.alert_email,
    alert_phone: tenant.alert_phone ?? '',
    calendar_url: tenant.calendar_url ?? '',
    system_prompt: tenant.system_prompt,
    welcome_message: tenant.welcome_message,
    theme_color: tenant.theme_color,
    voice_enabled: tenant.voice_enabled,
    starter_prompts: tenant.starter_prompts.join('\n'),
    allowed_origins: tenant.allowed_origins.join('\n'),
    monthly_reply_limit: String(tenant.monthly_reply_limit),
  }
}

function toInput(tenant: Tenant, form: FormState): TenantInput {
  return {
    ...toTenantInput(tenant),
    business_name: form.business_name.trim(),
    alert_email: form.alert_email.trim(),
    alert_phone: form.alert_phone.trim() || null,
    calendar_url: form.calendar_url.trim() || null,
    system_prompt: form.system_prompt,
    welcome_message: form.welcome_message.trim(),
    theme_color: form.theme_color.trim().toLowerCase(),
    voice_enabled: form.voice_enabled,
    starter_prompts: parseLines(form.starter_prompts),
    // Tidy first, THEN remove duplicates, so "https://a.com/" and "https://a.com" count as one.
    allowed_origins: [...new Set(parseLines(form.allowed_origins).map((o) => o.replace(/\/+$/, '').toLowerCase()))],
    monthly_reply_limit: Number(form.monthly_reply_limit),
  }
}

const MAX_STARTERS = STARTER_LIMIT
const MAX_STARTER_LENGTH = 60 // same limits as the server

function startersError(text: string): string | null {
  const lines = parseLines(text)
  if (lines.length > MAX_STARTERS) return `Use at most ${MAX_STARTERS} questions (one per line).`
  const long = lines.find((line) => [...line].length > MAX_STARTER_LENGTH)
  return long ? `“${long.slice(0, 24)}…” is longer than ${MAX_STARTER_LENGTH} characters.` : null
}

function validate(form: FormState) {
  const limit = Number(form.monthly_reply_limit)
  const badOrigin = parseLines(form.allowed_origins).find((o) => !ORIGIN.test(o.replace(/\/+$/, '')))
  return {
    business_name: form.business_name.trim() ? null : 'Enter the business name.',
    alert_email: EMAIL.test(form.alert_email.trim()) ? null : 'Enter a valid email address.',
    calendar_url: !form.calendar_url.trim() || /^https?:\/\/\S+$/i.test(form.calendar_url.trim()) ? null : 'Use a full web address starting with https://',
    welcome_message: form.welcome_message.trim() && form.welcome_message.length <= 500 ? null : 'Enter a greeting (up to 500 characters).',
    theme_color: COLOR.test(form.theme_color.trim()) ? null : 'Use a color like #2563eb.',
    starter_prompts: startersError(form.starter_prompts),
    allowed_origins: badOrigin ? `“${badOrigin}” should look like https://example.com (no page path).` : null,
    monthly_reply_limit: Number.isInteger(limit) && limit >= 0 && limit <= 1_000_000 ? null : 'Enter a whole number from 0 to 1,000,000.',
  }
}

export function SettingsTab({ tenant, onSaved }: { tenant: Tenant; onSaved: (tenant: Tenant) => void }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const [form, setForm] = useState<FormState>(() => toForm(tenant))
  const [busy, setBusy] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const errors = useMemo(() => validate(form), [form])
  const dirty = useMemo(() => JSON.stringify(toForm(tenant)) !== JSON.stringify(form), [tenant, form])
  const set = (field: Exclude<keyof FormState, 'voice_enabled'>) => (value: string) => setForm((current) => ({ ...current, [field]: value }))
  const show = (field: keyof typeof errors) => (submitted ? errors[field] : null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSubmitted(true)
    if (Object.values(errors).some(Boolean)) return
    setBusy(true)
    setFailure(null)
    try {
      const saved = await api.saveTenant(toInput(tenant, form))
      notify('Settings saved.')
      setForm(toForm(saved))
      setSubmitted(false)
      onSaved(saved)
    } catch (error) {
      setFailure(messageOf(error))
    } finally {
      setBusy(false)
    }
  }

  const accent = sanitizeColor(form.theme_color, '#2563eb')

  return (
    <form onSubmit={submit} noValidate aria-label="Client settings" className="space-y-6">
      <Card className="space-y-5">
        <h2 className="caption">Business</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextInput label="Business name" value={form.business_name} onChange={(e) => set('business_name')(e.target.value)} error={show('business_name')} />
          <TextInput label="Owner's email (lead alerts)" type="email" value={form.alert_email} onChange={(e) => set('alert_email')(e.target.value)} error={show('alert_email')} />
          <TextInput label="Owner's phone (optional)" value={form.alert_phone} onChange={(e) => set('alert_phone')(e.target.value)} maxLength={50} />
          <TextInput
            label="Booking link (optional)"
            type="url"
            value={form.calendar_url}
            onChange={(e) => set('calendar_url')(e.target.value)}
            placeholder="https://cal.com/their-name"
            hint="The assistant shares this when a visitor wants to book."
            error={show('calendar_url')}
          />
        </div>
      </Card>

      <Card className="space-y-5">
        <h2 className="caption">How the assistant behaves</h2>
        <TextArea
          label="Extra instructions"
          value={form.system_prompt}
          onChange={(e) => set('system_prompt')(e.target.value)}
          placeholder="Friendly and brief. Always offer to book a free consultation."
          hint="Tone, style and booking rules. Facts about the business belong in Knowledge, not here."
          className="min-h-28"
        />
      </Card>

      <Card className="space-y-5">
        <h2 className="caption">Chat window</h2>
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-4">
            <TextInput label="Greeting" value={form.welcome_message} onChange={(e) => set('welcome_message')(e.target.value)} error={show('welcome_message')} />
            <TextArea
              label="Starter questions (optional)"
              value={form.starter_prompts}
              onChange={(e) => set('starter_prompts')(e.target.value)}
              placeholder={'Do you take walk-ins?\nWhere do I park?\nWhat does a first visit cost?'}
              hint="Up to 3, one per line: the questions visitors can tap to start. Leave empty to use “What are your hours?”, “What do you charge?” and “Can I book a time?”."
              error={show('starter_prompts')}
              className="min-h-24"
            />
            <div className="space-y-1.5">
              <label htmlFor="theme-hex" className="caption block">
                Brand color
              </label>
              <div className="flex items-center gap-3">
                <input
                  type="color"
                  aria-label="Pick brand color"
                  value={accent}
                  onChange={(e) => set('theme_color')(e.target.value)}
                  className="h-10 w-14 cursor-pointer rounded-lg border border-line bg-bg p-1"
                />
                <input
                  id="theme-hex"
                  value={form.theme_color}
                  onChange={(e) => set('theme_color')(e.target.value)}
                  aria-invalid={show('theme_color') ? true : undefined}
                  className="w-32 rounded-lg border border-line bg-bg px-3 py-2 font-mono text-ink"
                />
              </div>
              {show('theme_color') && <p role="alert" className="text-xs text-bad">{show('theme_color')}</p>}
            </div>
            <label className="flex cursor-pointer items-start gap-3">
              <input
                type="checkbox"
                checked={form.voice_enabled}
                onChange={(e) => setForm((current) => ({ ...current, voice_enabled: e.target.checked }))}
                aria-describedby="voice-hint"
                className="mt-1 h-4 w-4 shrink-0 accent-accent"
              />
              <span>
                <span className="block text-ink">Let visitors talk instead of type</span>
                <span id="voice-hint" className="block text-xs text-ink-3">
                  Shows a microphone button in browsers that support it. Some browsers send the visitor&apos;s speech to their own online service to turn it into text. We never receive or store audio.
                </span>
              </span>
            </label>
          </div>
          <ChatPreview name={form.business_name} greeting={form.welcome_message} color={accent} starters={parseLines(form.starter_prompts).slice(0, MAX_STARTERS)} />
        </div>
      </Card>

      <Card className="space-y-5">
        <h2 className="caption">Access and plan</h2>
        <TextArea
          label="Websites allowed to show the assistant"
          value={form.allowed_origins}
          onChange={(e) => set('allowed_origins')(e.target.value)}
          placeholder={'https://acmedental.com\nhttps://www.acmedental.com'}
          hint="One per line, with https:// and no page path. Include the www version if it's used."
          error={show('allowed_origins')}
          className="font-mono text-sm"
        />
        <div className="space-y-2">
          <TextInput
            label="Replies included per month"
            type="number"
            min={0}
            value={form.monthly_reply_limit}
            onChange={(e) => set('monthly_reply_limit')(e.target.value)}
            error={show('monthly_reply_limit')}
            className="max-w-48"
          />
          <p className="text-xs text-ink-3">
            These buttons only set the reply limit. They don&apos;t charge anyone, because billing isn&apos;t connected yet.
          </p>
          <div className="flex flex-wrap gap-2">
            {PLAN_PRESETS.map((plan) => (
              <Button
                key={plan.key}
                variant={Number(form.monthly_reply_limit) === plan.replies ? 'primary' : 'secondary'}
                aria-pressed={Number(form.monthly_reply_limit) === plan.replies}
                onClick={() => set('monthly_reply_limit')(String(plan.replies))}
              >
                {plan.label} · {formatInt(plan.replies)}
              </Button>
            ))}
          </div>
        </div>
      </Card>

      {failure && <ErrorNote message={failure} />}
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" busy={busy} disabled={!dirty}>
          Save changes
        </Button>
        {dirty && (
          <Button
            variant="ghost"
            onClick={() => {
              setForm(toForm(tenant))
              setSubmitted(false)
              setFailure(null)
            }}
          >
            Discard
          </Button>
        )}
      </div>
    </form>
  )
}

/**
 * A small picture of the chat window, drawn from the same palette the real widget uses
 * (buildPalette), so what you see here is the colors visitors get. Inline styles, because the
 * widget's own CSS lives inside its Shadow DOM and doesn't exist on this page.
 */
function ChatPreview({ name, greeting, color, starters }: { name: string; greeting: string; color: string; starters: string[] }) {
  const p = useMemo(() => buildPalette(color), [color])
  return (
    <div
      aria-label="Preview of the chat window"
      role="img"
      className="w-full max-w-sm self-start overflow-hidden rounded-[28px] p-5 shadow-lg"
      style={{ background: p.surface, color: '#fff' }}
    >
      <p className="truncate text-xs" style={{ color: p.muted }}>
        {name || 'Business name'} AI assistant
      </p>
      <p className="mt-4 text-sm" style={{ color: p.bright }}>
        What are your hours?
      </p>
      <p className="mt-2 text-xl font-bold leading-snug">{greeting || 'Greeting'}</p>
      <div className="mt-4 grid grid-cols-2 gap-2">
        {startersFor(starters).slice(0, 2).map(({ text: label }) => (
          <span key={label} className="rounded-2xl px-3 py-3 text-sm font-bold" style={{ background: p.card, color: p.surface }}>
            {label}
          </span>
        ))}
      </div>
      <div className="mt-4 flex items-center rounded-full border p-1 pl-4 text-sm" style={{ borderColor: p.muted, color: p.muted }}>
        <span className="flex-1">Or ask anything</span>
        <span className="flex h-8 w-8 items-center justify-center rounded-full font-bold" style={{ background: p.bright, color: p.surface }}>
          ↑
        </span>
      </div>
    </div>
  )
}
