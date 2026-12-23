import type { Tenant } from './api'
import { useAdmin } from './context'
import { formatInt, formatUsd, monthLabel } from './format'
import { useLoad } from './hooks'
import { Card, ErrorNote, PageLoading, ProgressBar } from './ui'

export function UsageTab({ tenant }: { tenant: Tenant }) {
  const { api } = useAdmin()
  const { state, reload } = useLoad(() => api.usage(tenant.id, 6), [api, tenant.id])

  if (state.status === 'loading') return <PageLoading label="Loading usage" />
  if (state.status === 'error') return <ErrorNote message={state.message} onRetry={reload} />

  const [current, ...earlier] = state.data.months
  const limit = state.data.monthly_reply_limit
  const unpriced = state.data.months.reduce((sum, m) => sum + m.unpriced_replies, 0)

  return (
    <div className="space-y-6">
      {current && (
        <Card className="space-y-4">
          <p className="caption">{monthLabel(current.month)} (so far)</p>
          <div className="flex flex-wrap items-end gap-x-10 gap-y-3">
            <div>
              <p className="display text-6xl">{formatInt(current.replies)}</p>
              <p className="text-sm text-ink-3">of {formatInt(limit)} replies</p>
            </div>
            <div>
              <p className="display text-4xl">{formatUsd(current.estimated_cost_usd)}</p>
              <p className="text-sm text-ink-3">estimated AI cost</p>
            </div>
          </div>
          <ProgressBar value={current.replies} max={limit} label="Replies used this month" />
        </Card>
      )}

      <div className="overflow-x-auto rounded-xl border border-line-2">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="caption border-b border-line-2">
            <tr>
              <th className="px-4 py-3 font-normal">Month</th>
              <th className="px-4 py-3 text-right font-normal">Replies</th>
              <th className="px-4 py-3 text-right font-normal">Tokens in</th>
              <th className="px-4 py-3 text-right font-normal">Tokens out</th>
              <th className="px-4 py-3 text-right font-normal">Est. cost</th>
            </tr>
          </thead>
          <tbody>
            {[current, ...earlier].filter(Boolean).map((m) => (
              <tr key={m!.month} className="border-b border-line-2 last:border-0">
                <td className="px-4 py-3 text-ink">{monthLabel(m!.month)}</td>
                <td className="px-4 py-3 text-right">{formatInt(m!.replies)}</td>
                <td className="px-4 py-3 text-right">{formatInt(m!.input_tokens)}</td>
                <td className="px-4 py-3 text-right">{formatInt(m!.output_tokens)}</td>
                <td className="px-4 py-3 text-right">{formatUsd(m!.estimated_cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-ink-3">
        Costs are estimates from list prices for Claude only (search embeddings cost almost nothing).
        {unpriced > 0 && ` ${unpriced} replies used a model with no listed price and are not included.`} Your invoice from Anthropic is the source of truth.
      </p>
    </div>
  )
}
