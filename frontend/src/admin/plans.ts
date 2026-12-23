/**
 * The plan sizes from the pricing plan (conversations included per month). Business rules like
 * these live in ONE place so changing a plan is a one-line edit. A client's limit is just a
 * number on the server; these presets only save typing.
 */
export const PLAN_PRESETS = [
  { key: 'starter', label: 'Starter', replies: 300 },
  { key: 'growth', label: 'Growth', replies: 1000 },
  { key: 'pro', label: 'Pro', replies: 3000 },
] as const

export function planFor(limit: number) {
  return PLAN_PRESETS.find((plan) => plan.replies === limit) ?? null
}
