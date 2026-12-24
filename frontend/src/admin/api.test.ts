import { describe, expect, it, vi } from 'vitest'
import { AdminApiError, createAdminApi, describeDetail, toTenantInput, type Tenant } from './api'

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' }, ...init })

function setup(fetchMock: ReturnType<typeof vi.fn>, key: string | null = 'secret-key') {
  const onUnauthorized = vi.fn()
  const api = createAdminApi({ getKey: () => key, onUnauthorized, fetchImpl: fetchMock as unknown as typeof fetch })
  return { api, onUnauthorized }
}

const TENANT: Tenant = {
  id: 'id-1',
  slug: 'acme',
  business_name: 'Acme',
  system_prompt: '',
  alert_email: 'a@b.co',
  alert_phone: null,
  calendar_url: null,
  allowed_origins: [],
  is_active: true,
  monthly_reply_limit: 1000,
  welcome_message: 'Hi',
  theme_color: '#2563eb',
  voice_enabled: false,
  starter_prompts: [],
  created_at: '2026-12-01T00:00:00Z',
}

describe('requests', () => {
  it('sends the admin key on every call, never cookies', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json([]))
    await setup(fetchMock).api.listTenants()
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/v1/admin/tenants')
    expect(init.headers['X-Admin-Key']).toBe('secret-key')
    expect(init.credentials).toBe('omit')
  })

  it('posts the full client record as JSON', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(TENANT))
    await setup(fetchMock).api.saveTenant(toTenantInput(TENANT))
    const [, init] = fetchMock.mock.calls[0]!
    expect(init.method).toBe('POST')
    expect(init.headers['Content-Type']).toBe('application/json')
    const sent = JSON.parse(init.body)
    expect(sent.slug).toBe('acme')
    expect(sent).not.toHaveProperty('id') // the server decides ids and timestamps
    expect(sent).not.toHaveProperty('created_at')
  })

  it('uploads a file as multipart without setting the content type by hand', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ source: {}, chunk_count: 1, created: true }))
    const file = new File(['hello'], 'faq.txt', { type: 'text/plain' })
    await setup(fetchMock).api.uploadFile('id-1', file, 'src-9')
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/v1/admin/tenants/id-1/sources/upload')
    expect(init.body).toBeInstanceOf(FormData)
    expect((init.body as FormData).get('source_id')).toBe('src-9')
    expect((init.body as FormData).get('file')).toBeInstanceOf(File)
    expect(init.headers).not.toHaveProperty('Content-Type') // the browser adds the multipart boundary
  })

  it('escapes ids placed in the address', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json([]))
    await setup(fetchMock).api.listSources('../x?y')
    expect(fetchMock.mock.calls[0]![0]).toBe('/v1/admin/tenants/..%2Fx%3Fy/sources')
  })

  it('handles an empty 204 reply (delete)', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
    await expect(setup(fetchMock).api.deleteSource('t', 's')).resolves.toBeUndefined()
  })
})

describe('errors', () => {
  it('a 401 signs the admin out', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: 'Invalid or missing X-Admin-Key' }, { status: 401 }))
    const { api, onUnauthorized } = setup(fetchMock)
    await expect(api.listTenants()).rejects.toMatchObject({ status: 401 })
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('shows the server message for other failures', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ detail: 'Source not found' }, { status: 404 }))
    const error = await setup(fetchMock).api.getTenant('x').catch((e) => e)
    expect(error).toBeInstanceOf(AdminApiError)
    expect(error).toMatchObject({ status: 404, message: 'Source not found' })
  })

  it('turns validation problems into a readable sentence', async () => {
    const detail = [
      { loc: ['body', 'theme_color'], msg: 'String should match pattern' },
      { loc: ['body', 'alert_email'], msg: 'Field required' },
    ]
    const fetchMock = vi.fn().mockResolvedValue(json({ detail }, { status: 422 }))
    const error = await setup(fetchMock).api.saveTenant(toTenantInput(TENANT)).catch((e) => e)
    expect(error.message).toBe('theme_color: String should match pattern; alert_email: Field required')
  })

  it('says so when the server cannot be reached', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(setup(fetchMock).api.listTenants()).rejects.toMatchObject({ status: 0, message: "Couldn't reach the server." })
  })

  it('survives a non-JSON error page', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('<html>Bad gateway</html>', { status: 502 }))
    await expect(setup(fetchMock).api.listTenants()).rejects.toMatchObject({ status: 502 })
  })
})

describe('describeDetail', () => {
  it('handles strings, lists and junk', () => {
    expect(describeDetail('Tenant not found')).toBe('Tenant not found')
    expect(describeDetail([{ loc: ['body', 'x'], msg: 'bad' }])).toBe('x: bad')
    expect(describeDetail([{ msg: 'no location' }])).toBe('no location')
    expect(describeDetail(undefined)).toMatch(/something went wrong/i)
    expect(describeDetail([])).toMatch(/something went wrong/i)
  })
})

describe('toTenantInput', () => {
  it('drops server-owned fields and keeps the rest', () => {
    const input = toTenantInput(TENANT)
    expect(Object.keys(input)).not.toContain('id')
    expect(input.monthly_reply_limit).toBe(1000)
    expect(input.allowed_origins).toEqual([])
  })
})
