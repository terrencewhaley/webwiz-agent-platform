import { useState, type FormEvent } from 'react'
import { toTenantInput, type Tenant, type TenantInput, type UsageSummary } from './api'
import { useAdmin } from './context'
import { formatInt } from './format'
import { useLoad, messageOf } from './hooks'
import { PLAN_PRESETS, planFor } from './plans'
import { navigate, routeHref } from './router'
import { Badge, Button, Card, EmptyState, ErrorNote, PageLoading, ProgressBar, TextInput, useNotify } from './ui'

export function slugify(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
}

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

export function ClientsPage() {
  const { api } = useAdmin()
  const [creating, setCreating] = useState(false)
  const { state, reload } = useLoad(async () => {
    const tenants = await api.listTenants()
    const usage = await Promise.all(tenants.map((t) => api.usage(t.id, 1).catch(() => null)))
    return tenants.map((tenant, i) => ({ tenant, usage: usage[i] ?? null }))
  }, [api])

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="caption">{state.status === 'ready' ? `${state.data.length} total` : 'Clients'}</p>
          <h1 className="display text-5xl">
            Your <em className="text-accent">clients</em>
          </h1>
        </div>
        {!creating && (
          <Button variant="primary" onClick={() => setCreating(true)}>
            New client
          </Button>
        )}
      </header>

      {creating && (
        <NewClientForm
          existingSlugs={state.status === 'ready' ? state.data.map((c) => c.tenant.slug) : []}
          onCancel={() => setCreating(false)}
        />
      )}

      {state.status === 'loading' && <PageLoading label="Loading clients" />}
      {state.status === 'error' && <ErrorNote message={state.message} onRetry={reload} />}
      {state.status === 'ready' && state.data.length === 0 && !creating && (
        <EmptyState title="No clients yet">Add your first client, then teach their assistant about the business.</EmptyState>
      )}
      {state.status === 'ready' && state.data.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {state.data.map(({ tenant, usage }) => (
            <li key={tenant.id}>
              <ClientCard tenant={tenant} usage={usage} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ClientCard({ tenant, usage }: { tenant: Tenant; usage: UsageSummary | null }) {
  const used = usage?.months[0]?.replies ?? 0
  const plan = planFor(tenant.monthly_reply_limit)
  return (
    <a
      href={routeHref({ name: 'client', id: tenant.id, tab: 'knowledge' })}
      className="block h-full rounded-xl border border-line-2 bg-bg-2 p-5 transition hover:border-accent"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="display truncate text-3xl">{tenant.business_name}</h2>
          <p className="caption mt-1 truncate">{tenant.slug}</p>
        </div>
        <Badge tone={tenant.is_active ? 'good' : 'bad'}>{tenant.is_active ? 'Active' : 'Off'}</Badge>
      </div>
      <div className="mt-5 space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-ink-3">This month</span>
          <span className="text-ink">
            {usage ? `${formatInt(used)} of ${formatInt(tenant.monthly_reply_limit)}` : 'n/a'}
          </span>
        </div>
        <ProgressBar value={used} max={tenant.monthly_reply_limit} label={`${tenant.business_name} replies this month`} />
        <p className="caption pt-1">{plan ? `${plan.label} plan` : 'Custom plan'}</p>
      </div>
    </a>
  )
}

function NewClientForm({ existingSlugs, onCancel }: { existingSlugs: string[]; onCancel: () => void }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugEdited, setSlugEdited] = useState(false)
  const [email, setEmail] = useState('')
  const [limit, setLimit] = useState<number>(PLAN_PRESETS[1].replies)
  const [busy, setBusy] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const effectiveSlug = slugEdited ? slug : slugify(name)
  const errors = {
    name: name.trim() ? null : 'Enter the business name.',
    slug: !SLUG.test(effectiveSlug) || effectiveSlug.length < 2
      ? 'Use lowercase letters, numbers and single dashes.'
      : existingSlugs.includes(effectiveSlug)
        ? 'A client with this name already exists.'
        : null,
    email: EMAIL.test(email) ? null : "Enter the owner's email (lead alerts go here).",
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSubmitted(true)
    if (errors.name || errors.slug || errors.email) return
    setBusy(true)
    setFailure(null)
    const input: TenantInput = {
      slug: effectiveSlug,
      business_name: name.trim(),
      system_prompt: '',
      alert_email: email.trim(),
      alert_phone: null,
      calendar_url: null,
      allowed_origins: [],
      is_active: true,
      monthly_reply_limit: limit,
      welcome_message: 'Hi! How can I help you today?',
      theme_color: '#2563eb',
      voice_enabled: false,
      starter_prompts: [],
    }
    try {
      const tenant = await api.saveTenant(input)
      notify(`${tenant.business_name} was added.`)
      navigate({ name: 'client', id: tenant.id, tab: 'settings' })
    } catch (error) {
      setFailure(messageOf(error))
      setBusy(false)
    }
  }

  return (
    <Card>
      <form onSubmit={submit} noValidate className="space-y-5" aria-label="New client">
        <h2 className="display text-3xl">New client</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextInput label="Business name" value={name} onChange={(e) => setName(e.target.value)} error={submitted ? errors.name : null} autoFocus />
          <TextInput
            label="Short name (used in the website code)"
            value={effectiveSlug}
            onChange={(e) => {
              setSlug(e.target.value.toLowerCase())
              setSlugEdited(true)
            }}
            error={submitted || slugEdited ? errors.slug : null}
          />
          <TextInput label="Owner's email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={submitted ? errors.email : null} />
          <div className="space-y-1.5">
            <span className="caption block">Plan</span>
            <div className="flex gap-2">
              {PLAN_PRESETS.map((plan) => (
                <Button
                  key={plan.key}
                  variant={limit === plan.replies ? 'primary' : 'secondary'}
                  aria-pressed={limit === plan.replies}
                  onClick={() => setLimit(plan.replies)}
                  className="flex-1"
                >
                  {plan.label}
                </Button>
              ))}
            </div>
            <p className="text-xs text-ink-3">{formatInt(limit)} replies a month. You can change this later.</p>
          </div>
        </div>
        {failure && <ErrorNote message={failure} />}
        <div className="flex gap-3">
          <Button type="submit" variant="primary" busy={busy}>
            Create client
          </Button>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </form>
    </Card>
  )
}

export { toTenantInput }
