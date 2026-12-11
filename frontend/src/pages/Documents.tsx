import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { ApiError, api, type Document } from '../api'
import { AlertIcon, DocIcon, RefreshIcon, SearchIcon, TrashIcon, UploadIcon } from '../components/Icons'

const ALLOWED_EXTENSIONS = ['.md', '.txt', '.pdf'] as const
const MAX_UPLOAD_BYTES = 5 * 1024 * 1024

function hasAllowedExtension(filename: string): boolean {
  const lower = filename.toLowerCase()
  return ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function Documents() {
  const [items, setItems] = useState<Document[] | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [query, setQuery] = useState('')
  const inputRef = useRef<HTMLInputElement | null>(null)

  const load = useCallback(async () => {
    const data = await api.listDocuments()
    setItems(data)
  }, [])

  useEffect(() => {
    let active = true
    api
      .listDocuments()
      .then((data) => {
        if (active) setItems(data)
      })
      .catch((e: Error) => {
        if (active) setError(e.message)
      })
    return () => {
      active = false
    }
  }, [])

  function pickFile(candidate: File | null) {
    setError(null)
    setSuccess(null)
    if (!candidate) {
      setFile(null)
      return
    }
    if (!hasAllowedExtension(candidate.name)) {
      setError(`Unsupported file type "${candidate.name}". Allowed formats: .md, .txt, .pdf.`)
      return
    }
    if (candidate.size > MAX_UPLOAD_BYTES) {
      setError(`File exceeds the 5 MB upload limit (${formatBytes(candidate.size)}).`)
      return
    }
    setFile(candidate)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    setBusy(true)
    setError(null)
    setSuccess(null)
    try {
      const created = await api.uploadDocument(file)
      setFile(null)
      if (inputRef.current) inputRef.current.value = ''
      setSuccess(`Ingested "${created.title}" into the pgvector knowledge base.`)
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : (err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: string) {
    setError(null)
    setSuccess(null)
    setDeletingId(id)
    try {
      await api.deleteDocument(id)
      setConfirmDeleteId(null)
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : (err as Error).message)
    } finally {
      setDeletingId(null)
    }
  }

  function onDrop(e: DragEvent<HTMLFormElement>) {
    e.preventDefault()
    setDragging(false)
    const dropped = e.dataTransfer.files?.[0] ?? null
    pickFile(dropped)
  }

  const filtered = useMemo(() => {
    if (!items) return null
    const q = query.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (d) =>
        d.title.toLowerCase().includes(q) ||
        d.source.toLowerCase().includes(q) ||
        d.id.toLowerCase().includes(q),
    )
  }, [items, query])

  return (
    <section>
      <div className="page-header">
        <div>
          <h1 className="page-header__title">Knowledge Base Documents</h1>
          <p className="page-header__sub">
            Upload policy documents for RAG retrieval. Files are chunked, embedded, and deduplicated by SHA-256.
          </p>
        </div>

        <div className="page-header__actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => {
              setError(null)
              void load().catch((e: Error) => setError(e.message))
            }}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert--danger" role="alert" style={{ marginBottom: '1rem' }}>
          <AlertIcon size={17} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="alert alert--success" role="status" style={{ marginBottom: '1rem' }}>
          <span>{success}</span>
        </div>
      )}

      <form
        className={`dropzone ${dragging ? 'dropzone--active' : ''}`}
        onSubmit={submit}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <div className="doc-row__icon">
          <UploadIcon size={18} />
        </div>
        <div>
          <strong>{file ? file.name : 'Choose or drag a policy document to ingest'}</strong>
          <div className="field__hint" style={{ marginTop: 4 }}>
            {file
              ? `Ready to upload · ${formatBytes(file.size)}`
              : 'Supported formats: .md, .txt (UTF-8), .pdf · Max size: 5 MB'}
          </div>
        </div>

        <div className="dropzone__actions">
          <input
            ref={inputRef}
            aria-label="Document file"
            type="file"
            accept=".md,.txt,.pdf"
            onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
          />
          <button type="submit" className="btn btn--primary" disabled={!file || busy}>
            <UploadIcon size={15} />
            <span>{busy ? 'Ingesting…' : 'Upload & Ingest'}</span>
          </button>
        </div>
      </form>

      <div className="toolbar">
        <div className="search-input-wrap">
          <SearchIcon size={16} />
          <input
            className="input"
            type="search"
            aria-label="Filter documents"
            placeholder="Search by title, filename, or ID…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        {items && (
          <span className="badge badge--neutral tabular">
            {items.length} document{items.length === 1 ? '' : 's'}
          </span>
        )}
      </div>

      {items === null && !error && (
        <div className="panel panel--padded empty-state">
          <div className="spinner" style={{ margin: '0 auto 0.75rem' }} aria-hidden="true" />
          <p>Loading knowledge documents…</p>
        </div>
      )}

      {filtered && filtered.length === 0 && (
        <div className="panel empty-state">
          <div className="empty-state__icon">
            <DocIcon size={20} />
          </div>
          <h3>{items?.length === 0 ? 'No documents ingested' : 'No matching documents'}</h3>
          <p>
            {items?.length === 0
              ? 'Upload markdown, text, or PDF policy documents so the assistant can cite them accurately.'
              : 'Try a different search term.'}
          </p>
        </div>
      )}

      {filtered && filtered.length > 0 && (
        <ul className="list-stack">
          {filtered.map((doc) => {
            const confirming = confirmDeleteId === doc.id
            const isDeleting = deletingId === doc.id
            return (
              <li key={doc.id} className="doc-row">
                <div className="doc-row__info">
                  <div className="doc-row__icon">
                    <DocIcon size={18} />
                  </div>
                  <div>
                    <div className="doc-row__title">{doc.title}</div>
                    <div className="doc-row__sub">
                      <span>{doc.source}</span>
                      <span aria-hidden="true">•</span>
                      <span className="mono">{doc.id}</span>
                    </div>
                  </div>
                </div>

                <div className="convo-row__actions">
                  {confirming ? (
                    <>
                      <button
                        type="button"
                        className="btn btn--danger btn--sm"
                        disabled={isDeleting}
                        onClick={() => void remove(doc.id)}
                      >
                        {isDeleting ? 'Deleting…' : 'Confirm delete'}
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        disabled={isDeleting}
                        onClick={() => setConfirmDeleteId(null)}
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn--secondary btn--sm"
                      onClick={() => setConfirmDeleteId(doc.id)}
                    >
                      <TrashIcon size={14} />
                      <span>Delete</span>
                    </button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
