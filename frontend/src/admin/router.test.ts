import { describe, expect, it } from 'vitest'
import { parseRoute, routeHref } from './router'

const ID = '3fa85f64-5717-4562-b3fc-2c963f66afa6'

describe('parseRoute', () => {
  it('knows the client list', () => {
    for (const hash of ['', '#', '#/', '#/clients', '#/nonsense']) expect(parseRoute(hash)).toEqual({ name: 'clients' })
  })

  it('opens a client on the knowledge tab by default', () => {
    expect(parseRoute(`#/clients/${ID}`)).toEqual({ name: 'client', id: ID, tab: 'knowledge' })
  })

  it.each(['knowledge', 'leads', 'usage', 'settings', 'install'])('knows the %s tab', (tab) => {
    expect(parseRoute(`#/clients/${ID}/${tab}`)).toEqual({ name: 'client', id: ID, tab })
  })

  it('falls back to the default tab for an unknown one', () => {
    expect(parseRoute(`#/clients/${ID}/hacks`).name).toBe('client')
    expect(parseRoute(`#/clients/${ID}/hacks`)).toMatchObject({ tab: 'knowledge' })
  })

  it.each(['#/clients/not-a-uuid', '#/clients/../etc/passwd', `#/clients/${ID}x`, '#/clients/<script>'])(
    'refuses a malformed client id (%s)',
    (hash) => {
      expect(parseRoute(hash)).toEqual({ name: 'clients' })
    },
  )

  it('round-trips through routeHref', () => {
    const route = { name: 'client', id: ID, tab: 'leads' } as const
    expect(parseRoute(routeHref(route))).toEqual(route)
    expect(routeHref({ name: 'clients' })).toBe('#/')
  })
})
