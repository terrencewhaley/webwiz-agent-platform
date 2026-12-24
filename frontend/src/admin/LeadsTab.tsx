import type { Lead, Tenant } from './api'
import { downloadText, leadsToCsv } from './csv'
import { useAdmin } from './context'
import { formatDateTime } from './format'
import { useLoad } from './hooks'
import { Badge, Button, EmptyState, ErrorNote, PageLoading } from './ui'

const INTENT_LABEL: Record<Lead['intent'], string> = { quote: 'Quote', booking: 'Booking', question: 'Question', other: 'Other' }
const URGENCY_TONE = { urgent: 'bad', normal: 'neutral', low: 'neutral' } as const

export function LeadsTab({ tenant }: { tenant: Tenant }) {
  const { api } = useAdmin()
  const { state, reload } = useLoad(() => api.listLeads(tenant.id), [api, tenant.id])

  if (state.status === 'loading') return <PageLoading label="Loading leads" />
  if (state.status === 'error') return <ErrorNote message={state.message} onRetry={reload} />
  const leads = state.data
  if (leads.length === 0) {
    return <EmptyState title="No leads yet">When a visitor shares their name and contact details in the chat, they appear here.</EmptyState>
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="caption">{leads.length} {leads.length === 1 ? 'lead' : 'leads'}, newest first</p>
        <Button onClick={() => downloadText(`${tenant.slug}-leads.csv`, leadsToCsv(leads))}>Download CSV</Button>
      </div>
      <div className="overflow-x-auto rounded-xl border border-line-2">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="caption border-b border-line-2">
            <tr>
              <th className="px-4 py-3 font-normal">When</th>
              <th className="px-4 py-3 font-normal">Name</th>
              <th className="px-4 py-3 font-normal">Contact</th>
              <th className="px-4 py-3 font-normal">What they want</th>
              <th className="px-4 py-3 font-normal">Priority</th>
              <th className="px-4 py-3 font-normal">Alert</th>
            </tr>
          </thead>
          <tbody>
            {leads.map((lead) => (
              <tr key={lead.id} className="border-b border-line-2 align-top last:border-0">
                <td className="whitespace-nowrap px-4 py-3 text-ink-3">{formatDateTime(lead.created_at)}</td>
                <td className="px-4 py-3 font-medium text-ink">{lead.visitor_name}</td>
                <td className="px-4 py-3">{lead.visitor_contact}</td>
                <td className="px-4 py-3">{lead.inquiry_summary ?? ''}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1.5">
                    <Badge tone={URGENCY_TONE[lead.urgency] ?? 'neutral'}>{lead.urgency === 'urgent' ? 'Urgent' : lead.urgency === 'low' ? 'Low' : 'Normal'}</Badge>
                    <Badge tone="accent">{INTENT_LABEL[lead.intent] ?? 'Other'}</Badge>
                  </div>
                </td>
                <td className="px-4 py-3">
                  <Badge tone={lead.notified_via_aws ? 'good' : 'neutral'}>{lead.notified_via_aws ? 'Emailed' : 'Not emailed'}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
