import { useState } from 'react'
import type { Tenant } from './api'
import { routeHref } from './router'
import { Badge, Button, Card } from './ui'

export function InstallTab({ tenant }: { tenant: Tenant }) {
  const [copied, setCopied] = useState(false)
  const origin = window.location.origin
  const snippet = `<script src="${origin}/widget.js" data-tenant="${tenant.slug}" defer></script>`

  async function copy() {
    try {
      await navigator.clipboard.writeText(snippet)
      setCopied(true)
      setTimeout(() => setCopied(false), 2500)
    } catch {
      // Some browsers refuse clipboard access; select the text so Cmd+C works.
      const el = document.getElementById('embed-snippet')
      if (el) window.getSelection()?.selectAllChildren(el)
    }
  }

  const noSites = tenant.allowed_origins.length === 0
  return (
    <div className="space-y-6">
      <Card className="space-y-4">
        <h2 className="display text-3xl">Add the assistant to {tenant.business_name}&apos;s website</h2>
        <ol className="list-decimal space-y-2 pl-5 text-ink-2">
          <li>
            Make sure their website address is on the allowed list in{' '}
            <a className="text-accent underline" href={routeHref({ name: 'client', id: tenant.id, tab: 'settings' })}>
              Settings
            </a>
            . Visitors on any other site are refused.
          </li>
          <li>
            Paste this just before the closing <code className="font-mono text-ink">&lt;/body&gt;</code> tag of their pages:
          </li>
        </ol>
        <pre
          id="embed-snippet"
          tabIndex={0}
          className="overflow-x-auto rounded-lg border border-line bg-bg p-4 font-mono text-sm text-ink"
        >
          {snippet}
        </pre>
        <Button variant="primary" onClick={() => void copy()}>
          {copied ? 'Copied' : 'Copy code'}
        </Button>
        {['localhost', '127.0.0.1'].includes(window.location.hostname) && (
          <p className="text-xs text-ink-3">This address is your local test server. In production the code will use your real API address.</p>
        )}
      </Card>

      {tenant.voice_enabled && (
        <Card className="space-y-3">
          <h3 className="caption">For the microphone to work</h3>
          <ul className="list-disc space-y-1 pl-5 text-ink-2">
            <li>Their website must use https://.</li>
            <li>
              If the site sends a <code className="font-mono text-ink">Permissions-Policy</code> header, it must not block{' '}
              <code className="font-mono text-ink">microphone</code>.
            </li>
          </ul>
        </Card>
      )}

      <Card className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h3 className="caption">Websites allowed to show this assistant</h3>
          {noSites && <Badge tone="warn">None yet</Badge>}
        </div>
        {noSites ? (
          <p className="text-ink-2">No websites are listed, so the assistant won&apos;t appear anywhere. Add the client&apos;s website in Settings.</p>
        ) : (
          <ul className="space-y-1 font-mono text-sm text-ink">
            {tenant.allowed_origins.map((origin) => (
              <li key={origin}>{origin}</li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
