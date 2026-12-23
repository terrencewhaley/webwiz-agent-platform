import { createRoot } from 'react-dom/client'
import { normalizeApiBase } from './api'
import { App } from './App'
import widgetCss from './widget.css?inline'

export const HOST_TAG = 'webwiz-chat-widget'

/**
 * Applied to the host element (the one part of the widget that lives in the client's page).
 *
 * Why `!important` on everything: when a normal rule on the host page and a rule from inside
 * a shadow root conflict, the host page wins, BUT for `!important` rules the order flips and
 * the shadow root wins. So a hostile or just clumsy host stylesheet (`* { display: none !important }`)
 * can't hide or distort the widget.
 *
 * `all: initial` also cuts off the inherited properties (font, color, letter-spacing,
 * text-transform...) that would otherwise flow in from the host page's <body>.
 */
export const HOST_RESET_CSS = `
:host {
  all: initial !important;
  display: block !important;
  position: fixed !important;
  right: 0 !important;
  bottom: 0 !important;
  width: 0 !important;
  height: 0 !important;
  overflow: visible !important;
  z-index: 2147483647 !important;
  visibility: visible !important;
  opacity: 1 !important;
  transform: none !important;
  filter: none !important;
}
`

export interface MountOptions {
  tenant: string
  apiBase: string
  /** Mostly for tests. Defaults to the page's document. */
  doc?: Document
}

export interface MountedWidget {
  host: HTMLElement
  shadow: ShadowRoot
  destroy(): void
}

export function mountWidget({ tenant, apiBase, doc = document }: MountOptions): MountedWidget {
  normalizeApiBase(apiBase) // throws on a bad address, before anything is added to the page

  // Never mount twice, even if the embed <script> appears twice on the page.
  const existing = doc.documentElement.querySelector<HTMLElement>(HOST_TAG)
  if (existing?.shadowRoot) {
    return { host: existing, shadow: existing.shadowRoot, destroy: () => existing.remove() }
  }

  const host = doc.createElement(HOST_TAG) // a custom-element name: generic `div` rules don't match it
  // 'open' so tests and debugging can look inside. Note it isn't a security boundary (the host
  // page's own scripts could read the widget either way); the widget holds no secrets.
  const shadow = host.attachShadow({ mode: 'open' })

  const style = doc.createElement('style')
  style.textContent = HOST_RESET_CSS + widgetCss
  shadow.append(style)

  const container = doc.createElement('div')
  container.id = 'ww-root'
  shadow.append(container)

  // On <html>, not <body>: a `transform` or `filter` on the host site's <body> would turn our
  // `position: fixed` into "fixed relative to the body" and the widget would scroll away.
  doc.documentElement.append(host)

  const root = createRoot(container)
  root.render(<App tenant={tenant} apiBase={apiBase} />)

  return {
    host,
    shadow,
    destroy() {
      root.unmount()
      host.remove()
    },
  }
}
