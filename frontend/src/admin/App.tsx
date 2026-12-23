import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AdminApiError, createAdminApi } from './api'
import { clearKey, loadKey, loadMode, saveKey, saveMode, type Mode } from './auth'
import { ClientPage } from './ClientPage'
import { ClientsPage } from './ClientsPage'
import { AdminContext } from './context'
import { LoginScreen } from './LoginScreen'
import { routeHref, useRoute } from './router'
import { Button, NotifyProvider } from './ui'

export function App() {
  const [key, setKey] = useState<string | null>(loadKey)
  const keyRef = useRef(key)
  keyRef.current = key

  const [mode, setMode] = useState<Mode>(loadMode)
  useEffect(() => {
    document.documentElement.dataset.mode = mode
    saveMode(mode)
  }, [mode])

  const signOut = useCallback(() => {
    clearKey()
    setKey(null)
  }, [])

  const api = useMemo(() => createAdminApi({ getKey: () => keyRef.current, onUnauthorized: signOut }), [signOut])

  /** Returns an error message, or null once the key is accepted. */
  const login = useCallback(async (candidate: string): Promise<string | null> => {
    const probe = createAdminApi({ getKey: () => candidate, onUnauthorized: () => {} })
    try {
      await probe.listTenants()
    } catch (error) {
      if (error instanceof AdminApiError) return error.status === 401 ? "That key isn't right." : error.message
      return 'Something went wrong. Please try again.'
    }
    saveKey(candidate)
    setKey(candidate)
    return null
  }, [])

  if (!key) return <LoginScreen onLogin={login} />

  return (
    <AdminContext.Provider value={{ api, signOut }}>
      <NotifyProvider>
        <Shell mode={mode} onToggleMode={() => setMode(mode === 'dark' ? 'light' : 'dark')} onSignOut={signOut} />
      </NotifyProvider>
    </AdminContext.Provider>
  )
}

function Shell({ mode, onToggleMode, onSignOut }: { mode: Mode; onToggleMode: () => void; onSignOut: () => void }) {
  const route = useRoute()
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 border-b border-line-2 px-5 py-4 md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:flex-col md:items-stretch md:justify-start md:border-b-0 md:border-r">
        <a href={routeHref({ name: 'clients' })} className="block">
          <span className="caption block">The Web Wiz</span>
          <span className="display block text-3xl">
            Admin <em className="text-accent">console</em>
          </span>
        </a>
        <nav aria-label="Main" className="md:mt-8 md:flex-1">
          <a
            href={routeHref({ name: 'clients' })}
            aria-current="page"
            className="block rounded-lg bg-bg-2 px-3 py-2 text-sm font-medium text-ink"
          >
            Clients
          </a>
        </nav>
        <div className="flex items-center gap-2 md:flex-col md:items-stretch">
          <Button variant="ghost" onClick={onToggleMode} aria-label={`Switch to ${mode === 'dark' ? 'light' : 'dark'} mode`}>
            {mode === 'dark' ? 'Light mode' : 'Dark mode'}
          </Button>
          <Button variant="ghost" onClick={onSignOut}>
            Sign out
          </Button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-5 py-8 md:px-10">
        <div className="mx-auto max-w-5xl">
          {route.name === 'clients' ? <ClientsPage /> : <ClientPage key={route.id} id={route.id} tab={route.tab} />}
        </div>
      </main>
    </div>
  )
}
