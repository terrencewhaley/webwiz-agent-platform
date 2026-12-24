import { expect, type Page } from '@playwright/test'

/** A pretend admin API for browser tests: checks the key, remembers what was saved, records every call. */

export const ADMIN_URL = 'http://localhost:5198/admin/'
export const KEY = 'test-admin-key'
export const ACME_ID = '3fa85f64-5717-4562-b3fc-2c963f66afa6'

export interface Call {
  method: string
  path: string
  body: any
}

export function makeServer() {
  const tenants: any[] = [
    {
      id: ACME_ID,
      slug: 'acme-dental',
      business_name: 'Acme Dental',
      system_prompt: 'Friendly and brief.',
      alert_email: 'owner@acme.example',
      alert_phone: null,
      calendar_url: null,
      allowed_origins: ['https://acme-dental.example'],
      is_active: true,
      monthly_reply_limit: 1000,
      welcome_message: 'Hi! How can I help you today?',
      theme_color: '#2563eb',
      voice_enabled: false,
      starter_prompts: [],
      created_at: '2026-12-01T00:00:00Z',
    },
  ]
  const sources: any[] = [
    { id: 's-hours', tenant_id: ACME_ID, title: 'Hours', source_type: 'manual_rule', s3_key: null, source_url: null, last_synced_at: '2026-12-20T10:00:00Z', chunk_count: 1, raw_text: 'Open Monday to Friday, 9 to 5.' },
    { id: 's-faq', tenant_id: ACME_ID, title: 'Homepage FAQ', source_type: 'url', s3_key: null, source_url: 'https://acme.example/faq', last_synced_at: '2026-12-21T10:00:00Z', chunk_count: 3, raw_text: '' },
  ]
  const leads = [
    { id: 'l1', visitor_name: 'Sam Rivera', visitor_contact: 'sam@example.com', inquiry_summary: 'Wants a cleaning', intent: 'booking', urgency: 'urgent', notified_via_aws: true, created_at: '2026-12-22T15:30:00Z' },
    { id: 'l2', visitor_name: '=HYPERLINK("http://evil.example","x")', visitor_contact: '555-123-4567', inquiry_summary: null, intent: 'other', urgency: 'normal', notified_via_aws: false, created_at: '2026-12-21T09:00:00Z' },
  ]
  const calls: Call[] = []
  return { tenants, sources, leads, calls }
}

export type Server = ReturnType<typeof makeServer>

export async function mockApi(page: Page, server: Server) {
  await page.route('**/v1/admin/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/v1/admin', '')
    const method = request.method()
    const json = (status: number, body: unknown) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

    if (request.headers()['x-admin-key'] !== KEY) return json(401, { detail: 'Invalid or missing X-Admin-Key' })
    const contentType = request.headers()['content-type'] ?? ''
    const body = contentType.includes('application/json') && request.postData() ? JSON.parse(request.postData()!) : null
    server.calls.push({ method, path: path + url.search, body })

    if (path === '/tenants' && method === 'GET') return json(200, server.tenants)
    if (path === '/tenants' && method === 'POST') {
      const existing = server.tenants.findIndex((t) => t.slug === body.slug)
      const saved = { ...body, id: existing >= 0 ? server.tenants[existing].id : 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee', created_at: '2026-12-24T00:00:00Z' }
      if (existing >= 0) server.tenants[existing] = saved
      else server.tenants.push(saved)
      return json(200, saved)
    }
    const tenantMatch = path.match(/^\/tenants\/([^/]+)(\/.*)?$/)
    const id = tenantMatch?.[1]
    const rest = tenantMatch?.[2] ?? ''
    const tenant = server.tenants.find((t) => t.id === id)
    if (!tenant) return json(404, { detail: 'Tenant not found' })

    if (rest === '' && method === 'GET') return json(200, tenant)
    if (rest === '/usage')
      return json(200, {
        tenant_id: id,
        monthly_reply_limit: tenant.monthly_reply_limit,
        months: [
          { month: '2026-12', replies: 120, input_tokens: 180000, output_tokens: 24000, estimated_cost_usd: 1.2, unpriced_replies: 0 },
          { month: '2026-11', replies: 640, input_tokens: 900000, output_tokens: 99000, estimated_cost_usd: 5.58, unpriced_replies: 0 },
        ],
      })
    if (rest.startsWith('/leads')) return json(200, server.leads)
    if (rest === '/sources' && method === 'GET') return json(200, server.sources)
    const sourceMatch = rest.match(/^\/sources\/([^/]+)$/)
    if (sourceMatch && method === 'GET') {
      const source = server.sources.find((s) => s.id === sourceMatch[1])
      return source ? json(200, source) : json(404, { detail: 'Source not found' })
    }
    if (sourceMatch && method === 'DELETE') {
      server.sources = server.sources.filter((s) => s.id !== sourceMatch[1])
      return route.fulfill({ status: 204 })
    }
    if (rest === '/sources/rule' && method === 'POST') {
      const existing = server.sources.find((s) => s.id === body.source_id)
      const source = existing ?? { id: `s-${server.sources.length + 1}`, tenant_id: id, source_type: 'manual_rule', s3_key: null, source_url: null, chunk_count: 1 }
      Object.assign(source, { title: body.title, raw_text: body.content, last_synced_at: '2026-12-24T10:00:00Z' })
      if (!existing) server.sources.push(source)
      return json(existing ? 200 : 201, { source, chunk_count: 1, created: !existing })
    }
    if (rest === '/sources/url' && method === 'POST') {
      const source = server.sources.find((s) => s.id === body.source_id)
      return json(200, { source: source ?? { id: 's-new-url', title: body.title ?? body.url }, chunk_count: 2, created: !source })
    }
    return json(404, { detail: 'Not Found' })
  })
}

export async function signIn(page: Page) {
  await page.goto(ADMIN_URL)
  await page.getByLabel('Admin key').fill(KEY)
  await page.getByRole('button', { name: 'Unlock' }).click()
  await expect(page.getByRole('heading', { name: /your clients/i })).toBeVisible()
}

