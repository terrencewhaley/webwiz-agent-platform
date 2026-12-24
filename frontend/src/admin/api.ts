/**
 * The dashboard's client for /v1/admin/*. Every call carries the admin key in X-Admin-Key.
 *
 * Unlike the visitor widget, the person reading these errors is YOU, so the server's own
 * wording is shown (it's the most useful thing to see). A 401 means the key is wrong or was
 * changed, so we sign out instead of leaving a broken screen.
 */

export interface Tenant {
  id: string
  slug: string
  business_name: string
  system_prompt: string
  alert_email: string
  alert_phone: string | null
  calendar_url: string | null
  allowed_origins: string[]
  is_active: boolean
  monthly_reply_limit: number
  welcome_message: string
  theme_color: string
  voice_enabled: boolean
  /** Up to 3 tap-to-ask questions on the chat's opening screen. Empty = the built-in ones. */
  starter_prompts: string[]
  created_at: string
}

/** What the server accepts when creating or updating a client (it replaces ALL these fields). */
export type TenantInput = Omit<Tenant, 'id' | 'created_at'>

export interface SourceItem {
  id: string
  tenant_id: string
  title: string
  source_type: 'pdf' | 'txt' | 'url' | 'manual_rule'
  s3_key: string | null
  source_url: string | null
  last_synced_at: string | null
  chunk_count: number
}

export interface SourceDetail extends SourceItem {
  raw_text: string
}

export interface IngestResult {
  source: Omit<SourceItem, 'chunk_count'>
  chunk_count: number
  created: boolean
}

export interface Lead {
  id: string
  visitor_name: string
  visitor_contact: string
  inquiry_summary: string | null
  /** What the visitor wants and how soon, chosen by the assistant from fixed lists. */
  intent: 'quote' | 'booking' | 'question' | 'other'
  urgency: 'low' | 'normal' | 'urgent'
  notified_via_aws: boolean
  created_at: string
}

export interface MonthUsage {
  month: string
  replies: number
  input_tokens: number
  output_tokens: number
  estimated_cost_usd: number
  unpriced_replies: number
}

export interface UsageSummary {
  tenant_id: string
  monthly_reply_limit: number
  months: MonthUsage[]
}

export class AdminApiError extends Error {
  constructor(
    readonly status: number, // 0 means we never got an answer
    message: string,
  ) {
    super(message)
    this.name = 'AdminApiError'
  }
}

/** FastAPI sends either a string or a list of {loc, msg} validation problems. */
export function describeDetail(detail: unknown): string {
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((item) => {
        if (typeof item !== 'object' || item === null) return String(item)
        const { loc, msg } = item as { loc?: unknown; msg?: unknown }
        const where = Array.isArray(loc) ? loc.filter((part) => part !== 'body').join('.') : ''
        return `${where ? `${where}: ` : ''}${typeof msg === 'string' ? msg : 'is invalid'}`
      })
      .join('; ')
  }
  return 'Something went wrong on the server.'
}

export interface AdminApi {
  listTenants(): Promise<Tenant[]>
  getTenant(id: string): Promise<Tenant>
  saveTenant(input: TenantInput): Promise<Tenant>
  listSources(tenantId: string): Promise<SourceItem[]>
  getSource(tenantId: string, sourceId: string): Promise<SourceDetail>
  saveRule(tenantId: string, body: { title: string; content: string; source_id?: string }): Promise<IngestResult>
  saveUrl(tenantId: string, body: { url: string; title?: string; source_id?: string }): Promise<IngestResult>
  uploadFile(tenantId: string, file: File, sourceId?: string): Promise<IngestResult>
  deleteSource(tenantId: string, sourceId: string): Promise<void>
  listLeads(tenantId: string, limit?: number): Promise<Lead[]>
  usage(tenantId: string, months?: number): Promise<UsageSummary>
}

export interface AdminApiOptions {
  getKey: () => string | null
  onUnauthorized: () => void
  fetchImpl?: typeof fetch
  baseUrl?: string
}

const QUICK_MS = 30_000
const INGEST_MS = 120_000 // reading a big PDF and embedding it can take a while

export function createAdminApi({ getKey, onUnauthorized, fetchImpl, baseUrl = '' }: AdminApiOptions): AdminApi {
  const doFetch: typeof fetch = fetchImpl ?? ((...args) => fetch(...args))

  async function request<T>(
    method: string,
    path: string,
    options: { json?: unknown; form?: FormData; timeoutMs?: number } = {},
  ): Promise<T> {
    const headers: Record<string, string> = { 'X-Admin-Key': getKey() ?? '' }
    let body: BodyInit | undefined
    if (options.json !== undefined) {
      headers['Content-Type'] = 'application/json'
      body = JSON.stringify(options.json)
    } else if (options.form) {
      body = options.form // the browser adds the multipart boundary itself; never set it by hand
    }

    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? QUICK_MS)
    let response: Response
    try {
      response = await doFetch(`${baseUrl}${path}`, { method, headers, body, credentials: 'omit', signal: controller.signal })
    } catch {
      throw new AdminApiError(0, controller.signal.aborted ? 'The server took too long to answer.' : "Couldn't reach the server.")
    } finally {
      clearTimeout(timer)
    }

    if (response.status === 401) {
      onUnauthorized()
      throw new AdminApiError(401, 'The admin key was rejected.')
    }
    if (!response.ok) {
      let detail: unknown
      try {
        detail = ((await response.json()) as { detail?: unknown }).detail
      } catch {
        /* not JSON */
      }
      throw new AdminApiError(response.status, describeDetail(detail))
    }
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  }

  const tenantPath = (id: string) => `/v1/admin/tenants/${encodeURIComponent(id)}`

  return {
    listTenants: () => request('GET', '/v1/admin/tenants'),
    getTenant: (id) => request('GET', tenantPath(id)),
    saveTenant: (input) => request('POST', '/v1/admin/tenants', { json: input }),
    listSources: (id) => request('GET', `${tenantPath(id)}/sources`),
    getSource: (id, sourceId) => request('GET', `${tenantPath(id)}/sources/${encodeURIComponent(sourceId)}`),
    saveRule: (id, body) => request('POST', `${tenantPath(id)}/sources/rule`, { json: body, timeoutMs: INGEST_MS }),
    saveUrl: (id, body) => request('POST', `${tenantPath(id)}/sources/url`, { json: body, timeoutMs: INGEST_MS }),
    uploadFile(id, file, sourceId) {
      const form = new FormData()
      form.append('file', file)
      if (sourceId) form.append('source_id', sourceId)
      return request('POST', `${tenantPath(id)}/sources/upload`, { form, timeoutMs: INGEST_MS })
    },
    deleteSource: (id, sourceId) => request('DELETE', `${tenantPath(id)}/sources/${encodeURIComponent(sourceId)}`),
    listLeads: (id, limit = 500) => request('GET', `${tenantPath(id)}/leads?limit=${limit}`),
    usage: (id, months = 6) => request('GET', `${tenantPath(id)}/usage?months=${months}`),
  }
}

/** The form's values back into the shape the server wants. Blank optional fields become null. */
export function toTenantInput(tenant: Tenant): TenantInput {
  const { id: _id, created_at: _createdAt, ...input } = tenant
  return input
}
