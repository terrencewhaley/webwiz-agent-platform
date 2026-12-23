/**
 * The script a client pastes into their website:
 *
 *   <script src="https://YOUR-API/widget.js" data-tenant="acme-dental" defer></script>
 *
 * `data-api` can override where the API lives; by default it is wherever this script came from.
 */
import { mountWidget } from './mount'

// Must be read NOW, while the script runs; document.currentScript is empty later.
// (The fallback covers the Vite dev page, which loads this as a module.)
const script =
  (document.currentScript as HTMLScriptElement | null) ?? document.querySelector<HTMLScriptElement>('script[data-tenant]')

function boot(): void {
  if (!script) {
    console.warn('[WebWiz widget] could not find its <script> tag')
    return
  }
  const tenant = script.dataset.tenant?.trim()
  if (!tenant) {
    console.warn('[WebWiz widget] add data-tenant="your-business-slug" to the script tag')
    return
  }
  try {
    const apiBase = script.dataset.api?.trim() || new URL(script.src, location.href).origin
    mountWidget({ tenant, apiBase })
  } catch (error) {
    console.warn('[WebWiz widget] could not start:', error)
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true })
} else {
  boot()
}

export { mountWidget }
