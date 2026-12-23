import { useState } from 'react'
import { toTenantInput, type Tenant } from './api'
import { useAdmin } from './context'
import { formatInt } from './format'
import { messageOf, useLoad } from './hooks'
import { InstallTab } from './InstallTab'
import { KnowledgeTab } from './KnowledgeTab'
import { LeadsTab } from './LeadsTab'
import { planFor } from './plans'
import { routeHref, TABS, type Tab } from './router'
import { SettingsTab } from './SettingsTab'
import { UsageTab } from './UsageTab'
import { Badge, Button, ErrorNote, PageLoading, ProgressBar, Toggle, useNotify } from './ui'

const TAB_LABELS: Record<Tab, string> = {
  knowledge: 'Knowledge',
  leads: 'Leads',
  usage: 'Usage',
  settings: 'Settings',
  install: 'Install',
}

export function ClientPage({ id, tab }: { id: string; tab: Tab }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const tenantLoad = useLoad(() => api.getTenant(id), [api, id])
  const usageLoad = useLoad(() => api.usage(id, 1), [api, id])
  const [confirmingOff, setConfirmingOff] = useState(false)
  const [switching, setSwitching] = useState(false)

  if (tenantLoad.state.status === 'loading') return <PageLoading label="Loading client" />
  if (tenantLoad.state.status === 'error') {
    return (
      <div className="space-y-4">
        <BackLink />
        <ErrorNote message={tenantLoad.state.message} onRetry={tenantLoad.reload} />
      </div>
    )
  }

  const tenant = tenantLoad.state.data
  const used = usageLoad.state.status === 'ready' ? (usageLoad.state.data.months[0]?.replies ?? 0) : 0

  async function setActive(next: boolean) {
    setSwitching(true)
    try {
      const saved = await api.saveTenant({ ...toTenantInput(tenant), is_active: next })
      tenantLoad.setData(saved)
      notify(next ? `${saved.business_name} is switched on.` : `${saved.business_name} is switched off.`)
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setSwitching(false)
      setConfirmingOff(false)
    }
  }

  function onTenantChanged(updated: Tenant) {
    tenantLoad.setData(updated)
    usageLoad.reload()
  }

  return (
    <div className="space-y-8">
      <BackLink />
      <header className="space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="display text-5xl">{tenant.business_name}</h1>
            <p className="caption mt-2">{tenant.slug}</p>
          </div>
          <div className="flex items-center gap-3">
            <Badge tone={tenant.is_active ? 'good' : 'bad'}>{tenant.is_active ? 'Active' : 'Off'}</Badge>
            <Toggle
              checked={tenant.is_active}
              disabled={switching}
              label={`Assistant for ${tenant.business_name} is ${tenant.is_active ? 'on' : 'off'}`}
              onChange={(next) => (next ? void setActive(true) : setConfirmingOff(true))}
            />
          </div>
        </div>

        {confirmingOff && (
          <div role="alertdialog" aria-label="Confirm switching off" className="tint-warn flex flex-wrap items-center justify-between gap-3 rounded-lg px-4 py-3 text-sm">
            <span>Switch off {tenant.business_name}&apos;s assistant? Visitors will stop getting answers until you switch it back on.</span>
            <span className="flex gap-2">
              <Button variant="danger" busy={switching} onClick={() => void setActive(false)}>
                Switch off
              </Button>
              <Button variant="ghost" onClick={() => setConfirmingOff(false)}>
                Cancel
              </Button>
            </span>
          </div>
        )}

        <div className="max-w-md space-y-2">
          <div className="flex justify-between text-sm">
            <span className="text-ink-3">{planFor(tenant.monthly_reply_limit)?.label ?? 'Custom'} plan · replies this month</span>
            <span className="text-ink">
              {formatInt(used)} of {formatInt(tenant.monthly_reply_limit)}
            </span>
          </div>
          <ProgressBar value={used} max={tenant.monthly_reply_limit} label="Replies used this month" />
        </div>
      </header>

      <nav aria-label="Client sections" className="flex gap-1 overflow-x-auto border-b border-line-2">
        {TABS.map((t) => (
          <a
            key={t}
            href={routeHref({ name: 'client', id, tab: t })}
            aria-current={t === tab ? 'page' : undefined}
            className={`-mb-px whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition ${
              t === tab ? 'border-accent text-ink' : 'border-transparent text-ink-3 hover:text-ink'
            }`}
          >
            {TAB_LABELS[t]}
          </a>
        ))}
      </nav>

      <section aria-label={TAB_LABELS[tab]}>
        {tab === 'knowledge' && <KnowledgeTab tenant={tenant} />}
        {tab === 'leads' && <LeadsTab tenant={tenant} />}
        {tab === 'usage' && <UsageTab tenant={tenant} />}
        {tab === 'settings' && <SettingsTab tenant={tenant} onSaved={onTenantChanged} />}
        {tab === 'install' && <InstallTab tenant={tenant} />}
      </section>
    </div>
  )
}

function BackLink() {
  return (
    <a href={routeHref({ name: 'clients' })} className="caption inline-block hover:text-ink">
      ← All clients
    </a>
  )
}
