import { useEffect, useMemo, useState } from 'react'
import { ApiError, createApi, type Api, type WidgetConfig } from './api'
import { ChatWidget } from './ChatWidget'
import { useChat } from './useChat'
import { useVoice } from './useVoice'

type ConfigState = { status: 'loading' } | { status: 'ready'; config: WidgetConfig } | { status: 'failed' }

function useWidgetConfig(api: Api, tenant: string): ConfigState {
  const [state, setState] = useState<ConfigState>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    api.getConfig(tenant, controller.signal).then(
      (config) => setState({ status: 'ready', config }),
      (error: unknown) => {
        if (controller.signal.aborted) return
        // A misconfigured widget must stay invisible on the client's site, not show an error.
        console.warn('[WebWiz widget] not shown:', error instanceof ApiError ? error.kind : error)
        setState({ status: 'failed' })
      },
    )
    return () => controller.abort()
  }, [api, tenant])

  return state
}

function Chat({ api, tenant, config }: { api: Api; tenant: string; config: WidgetConfig }) {
  const chat = useChat(api, tenant, config.welcome_message)
  const voice = useVoice(config.voice_enabled, (heard) => void chat.send(heard))
  return <ChatWidget config={config} chat={chat} voice={voice} />
}

export function App({ tenant, apiBase }: { tenant: string; apiBase: string }) {
  const api = useMemo(() => createApi(apiBase), [apiBase])
  const state = useWidgetConfig(api, tenant)
  if (state.status !== 'ready') return null
  return <Chat api={api} tenant={tenant} config={state.config} />
}
