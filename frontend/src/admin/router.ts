import { useSyncExternalStore } from 'react'

export const TABS = ['knowledge', 'leads', 'usage', 'settings', 'install'] as const
export type Tab = (typeof TABS)[number]

export type Route = { name: 'clients' } | { name: 'client'; id: string; tab: Tab }

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** "#/clients/<id>/leads" -> a route. Anything unrecognised means the client list. */
export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  if (parts[0] === 'clients' && parts[1] && UUID.test(parts[1])) {
    const tab = TABS.find((t) => t === parts[2]) ?? 'knowledge'
    return { name: 'client', id: parts[1].toLowerCase(), tab }
  }
  return { name: 'clients' }
}

export function routeHref(route: Route): string {
  return route.name === 'clients' ? '#/' : `#/clients/${route.id}/${route.tab}`
}

export function navigate(route: Route): void {
  window.location.hash = routeHref(route)
}

function subscribe(callback: () => void): () => void {
  window.addEventListener('hashchange', callback)
  return () => window.removeEventListener('hashchange', callback)
}

// A new object on every call would re-render forever, so the route is kept by its hash.
export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash)
  return parseRoute(hash)
}
