import { useRef, useState, type FormEvent } from 'react'
import type { SourceItem, Tenant } from './api'
import { useAdmin } from './context'
import { timeAgo } from './format'
import { messageOf, useLoad } from './hooks'
import { Badge, Button, Card, ConfirmButton, EmptyState, ErrorNote, PageLoading, TextArea, TextInput, useNotify } from './ui'

const MAX_UPLOAD_MB = 10
const TYPE_LABELS: Record<SourceItem['source_type'], string> = {
  manual_rule: 'Rule',
  url: 'Web page',
  pdf: 'PDF',
  txt: 'Text file',
}

export function KnowledgeTab({ tenant }: { tenant: Tenant }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const { state, reload } = useLoad(() => api.listSources(tenant.id), [api, tenant.id])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [editing, setEditing] = useState<{ id: string; title: string; content: string } | null>(null)

  /** Runs one action on one source, with a busy marker and a success or error message. */
  async function run(sourceId: string, action: () => Promise<string>) {
    setBusyId(sourceId)
    try {
      notify(await action())
      reload()
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setBusyId(null)
    }
  }

  async function startEdit(source: SourceItem) {
    setBusyId(source.id)
    try {
      const detail = await api.getSource(tenant.id, source.id)
      setEditing({ id: source.id, title: detail.title, content: detail.raw_text })
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-8">
      <AddKnowledge tenant={tenant} onSaved={reload} />

      <div className="space-y-3">
        <h2 className="caption">What the assistant knows</h2>
        {state.status === 'loading' && <PageLoading label="Loading documents" />}
        {state.status === 'error' && <ErrorNote message={state.message} onRetry={reload} />}
        {state.status === 'ready' && state.data.length === 0 && (
          <EmptyState title="Nothing yet">Add a rule, a web page or a document above. The assistant only answers from what's here.</EmptyState>
        )}
        {state.status === 'ready' && state.data.length > 0 && (
          <ul className="space-y-3">
            {state.data.map((source) => (
              <li key={source.id}>
                {editing?.id === source.id ? (
                  <RuleForm
                    tenant={tenant}
                    sourceId={source.id}
                    initial={editing}
                    onDone={() => {
                      setEditing(null)
                      reload()
                    }}
                    onCancel={() => setEditing(null)}
                  />
                ) : (
                  <SourceRow
                    source={source}
                    busy={busyId === source.id}
                    onEdit={() => void startEdit(source)}
                    onResync={() =>
                      run(source.id, async () => {
                        const result = await api.saveUrl(tenant.id, { url: source.source_url ?? '', title: source.title, source_id: source.id })
                        return `Re-synced “${source.title}” (${result.chunk_count} chunks).`
                      })
                    }
                    onReplaceFile={(file) =>
                      run(source.id, async () => {
                        const result = await api.uploadFile(tenant.id, file, source.id)
                        return `Replaced “${source.title}” (${result.chunk_count} chunks).`
                      })
                    }
                    onDelete={() =>
                      run(source.id, async () => {
                        await api.deleteSource(tenant.id, source.id)
                        return `Deleted “${source.title}”.`
                      })
                    }
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

function SourceRow({ source, busy, onEdit, onResync, onReplaceFile, onDelete }: {
  source: SourceItem
  busy: boolean
  onEdit: () => void
  onResync: () => void
  onReplaceFile: (file: File) => void
  onDelete: () => void
}) {
  const fileInput = useRef<HTMLInputElement>(null)
  return (
    <Card className="flex flex-wrap items-center justify-between gap-4 !p-4">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="truncate text-base font-medium text-ink">{source.title}</h3>
          <Badge>{TYPE_LABELS[source.source_type]}</Badge>
        </div>
        <p className="caption normal-case">
          {source.chunk_count} {source.chunk_count === 1 ? 'chunk' : 'chunks'}
          {source.last_synced_at && ` · synced ${timeAgo(source.last_synced_at)}`}
          {source.source_url && ` · ${source.source_url}`}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {source.source_type === 'manual_rule' && (
          <Button variant="ghost" busy={busy} onClick={onEdit}>
            Edit
          </Button>
        )}
        {source.source_type === 'url' && source.source_url && (
          <Button variant="ghost" busy={busy} onClick={onResync}>
            Re-sync
          </Button>
        )}
        {(source.source_type === 'pdf' || source.source_type === 'txt') && (
          <>
            <Button variant="ghost" busy={busy} onClick={() => fileInput.current?.click()}>
              Replace file
            </Button>
            <input
              ref={fileInput}
              type="file"
              hidden
              accept=".pdf,.txt,.md"
              aria-label={`Replacement file for ${source.title}`}
              onChange={(e) => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (file) onReplaceFile(file)
              }}
            />
          </>
        )}
        <ConfirmButton label="Delete" busy={busy} onConfirm={onDelete} />
      </div>
    </Card>
  )
}

type Mode = 'rule' | 'url' | 'file'

function AddKnowledge({ tenant, onSaved }: { tenant: Tenant; onSaved: () => void }) {
  const [mode, setMode] = useState<Mode>('rule')
  return (
    <Card className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="display text-3xl">Teach the assistant</h2>
        <div role="group" aria-label="What to add" className="flex gap-1">
          {(['rule', 'url', 'file'] as const).map((m) => (
            <Button key={m} variant={mode === m ? 'primary' : 'ghost'} aria-pressed={mode === m} onClick={() => setMode(m)}>
              {m === 'rule' ? 'Rule' : m === 'url' ? 'Web page' : 'File'}
            </Button>
          ))}
        </div>
      </div>
      {mode === 'rule' && <RuleForm tenant={tenant} onDone={onSaved} />}
      {mode === 'url' && <UrlForm tenant={tenant} onDone={onSaved} />}
      {mode === 'file' && <FileForm tenant={tenant} onDone={onSaved} />}
    </Card>
  )
}

/** Used both to add a new rule and to edit an existing one (when `sourceId` is given). */
function RuleForm({ tenant, sourceId, initial, onDone, onCancel }: {
  tenant: Tenant
  sourceId?: string
  initial?: { title: string; content: string }
  onDone: () => void
  onCancel?: () => void
}) {
  const { api } = useAdmin()
  const notify = useNotify()
  const [title, setTitle] = useState(initial?.title ?? '')
  const [content, setContent] = useState(initial?.content ?? '')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!title.trim() || !content.trim()) return
    setBusy(true)
    try {
      const result = await api.saveRule(tenant.id, { title: title.trim(), content: content.trim(), source_id: sourceId })
      notify(`Saved “${title.trim()}” (${result.chunk_count} ${result.chunk_count === 1 ? 'chunk' : 'chunks'}).`)
      if (!sourceId) {
        setTitle('')
        setContent('')
      }
      onDone()
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setBusy(false)
    }
  }

  const form = (
    <form onSubmit={submit} className="space-y-4" aria-label={sourceId ? 'Edit rule' : 'Add rule'}>
      <TextInput label="Title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Opening hours" maxLength={255} required />
      <TextArea
        label="What the assistant should know"
        value={content}
        onChange={(e) => setContent(e.target.value)}
        placeholder="We are open Monday to Friday, 9am to 5pm. Closed on weekends."
        className="min-h-32"
        required
      />
      <div className="flex gap-3">
        <Button type="submit" variant="primary" busy={busy}>
          {sourceId ? 'Save changes' : 'Save rule'}
        </Button>
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  )
  return sourceId ? <Card>{form}</Card> : form
}

function UrlForm({ tenant, onDone }: { tenant: Tenant; onDone: () => void }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    try {
      const result = await api.saveUrl(tenant.id, { url: url.trim(), title: title.trim() || undefined })
      notify(`Added “${result.source.title}” (${result.chunk_count} chunks).`)
      setUrl('')
      setTitle('')
      onDone()
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" aria-label="Add web page">
      <TextInput label="Web page address" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/faq" required />
      <TextInput label="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={255} />
      <Button type="submit" variant="primary" busy={busy}>
        Read this page
      </Button>
    </form>
  )
}

function FileForm({ tenant, onDone }: { tenant: Tenant; onDone: () => void }) {
  const { api } = useAdmin()
  const notify = useNotify()
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const tooBig = file !== null && file.size > MAX_UPLOAD_MB * 1024 * 1024

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file || tooBig) return
    setBusy(true)
    try {
      const result = await api.uploadFile(tenant.id, file)
      notify(`Added “${result.source.title}” (${result.chunk_count} chunks).`)
      setFile(null)
      ;(event.target as HTMLFormElement).reset()
      onDone()
    } catch (error) {
      notify(messageOf(error), 'bad')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" aria-label="Add file">
      <TextInput
        label="PDF, text or markdown file"
        type="file"
        accept=".pdf,.txt,.md"
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        error={tooBig ? `That file is over ${MAX_UPLOAD_MB} MB.` : null}
        hint={`Up to ${MAX_UPLOAD_MB} MB. Scanned PDFs (images of text) can't be read.`}
        required
      />
      <Button type="submit" variant="primary" busy={busy} disabled={!file || tooBig}>
        Upload
      </Button>
    </form>
  )
}
