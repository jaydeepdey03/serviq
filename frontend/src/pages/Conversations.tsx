import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type ConversationSummary } from '../api'
import { useAuth } from '../authContext'
import { StatusBadge } from '../components/Badges'
import { AlertIcon, ChatIcon, PlusIcon, RefreshIcon, SearchIcon } from '../components/Icons'

type StatusFilter = 'all' | 'open' | 'closed'

export default function Conversations() {
  const { me } = useAuth()
  const navigate = useNavigate()
  const [items, setItems] = useState<ConversationSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [closingId, setClosingId] = useState<string | null>(null)
  const [filter, setFilter] = useState<StatusFilter>('all')
  const [query, setQuery] = useState('')

  const load = useCallback(async () => {
    setError(null)
    const data = await api.listConversations()
    setItems(data)
  }, [])

  useEffect(() => {
    let active = true
    api
      .listConversations()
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

  async function create() {
    setError(null)
    setCreating(true)
    try {
      const { id } = await api.createConversation()
      navigate(`/c/${id}`)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setCreating(false)
    }
  }

  async function closeConversation(id: string) {
    setError(null)
    setClosingId(id)
    try {
      await api.closeConversation(id)
      await load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setClosingId(null)
    }
  }

  const counts = useMemo(() => {
    const all = items?.length ?? 0
    const open = items?.filter((c) => c.status === 'open').length ?? 0
    const closed = items?.filter((c) => c.status === 'closed').length ?? 0
    return { all, open, closed }
  }, [items])

  const filtered = useMemo(() => {
    if (!items) return null
    const q = query.trim().toLowerCase()
    return items.filter((c) => {
      if (filter !== 'all' && c.status !== filter) return false
      if (!q) return true
      return c.id.toLowerCase().includes(q) || c.customer_id.toLowerCase().includes(q)
    })
  }, [items, filter, query])

  const isStaff = me?.role !== 'customer'

  return (
    <section>
      <div className="page-header">
        <div>
          <h1 className="page-header__title">Conversations</h1>
          <p className="page-header__sub">
            {isStaff
              ? 'Inspect customer support threads, tool traces, and closure status across all accounts.'
              : 'Ask about orders, track deliveries, request cancellations or refunds, and read store policies.'}
          </p>
        </div>

        <div className="page-header__actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => void load().catch((e: Error) => setError(e.message))}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
          {me?.role === 'customer' && (
            <button type="button" className="btn btn--primary" onClick={create} disabled={creating}>
              <PlusIcon size={16} />
              <span>{creating ? 'Creating…' : 'New conversation'}</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert--danger" role="alert" style={{ marginBottom: '1rem' }}>
          <AlertIcon size={17} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="toolbar">
        <div className="search-input-wrap">
          <SearchIcon size={16} />
          <input
            className="input"
            type="search"
            aria-label="Filter conversations"
            placeholder={isStaff ? 'Search by customer ID or thread ID…' : 'Search by thread ID…'}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="filter-pills" role="group" aria-label="Filter by status">
          {(['all', 'open', 'closed'] as const).map((status) => (
            <button
              key={status}
              type="button"
              className={`filter-pill ${filter === status ? 'filter-pill--active' : ''}`}
              onClick={() => setFilter(status)}
            >
              {status === 'all' ? `All (${counts.all})` : status === 'open' ? `Open (${counts.open})` : `Closed (${counts.closed})`}
            </button>
          ))}
        </div>
      </div>

      {items === null && !error && (
        <div className="panel panel--padded empty-state">
          <div className="spinner" style={{ margin: '0 auto 0.75rem' }} aria-hidden="true" />
          <p>Loading conversations…</p>
        </div>
      )}

      {filtered && filtered.length === 0 && (
        <div className="panel empty-state">
          <div className="empty-state__icon">
            <ChatIcon size={20} />
          </div>
          <h3>{items?.length === 0 ? 'No conversations yet' : 'No matching conversations'}</h3>
          <p>
            {items?.length === 0
              ? isStaff
                ? 'Customer support conversations will appear here once opened.'
                : 'Start a conversation to look up an order, check delivery, or ask a policy question.'
              : 'Try clearing your search or switching the status filter.'}
          </p>
          {me?.role === 'customer' && items?.length === 0 && (
            <button type="button" className="btn btn--primary" onClick={create} disabled={creating}>
              <PlusIcon size={16} />
              <span>Start first conversation</span>
            </button>
          )}
        </div>
      )}

      {filtered && filtered.length > 0 && (
        <ul className="list-stack">
          {filtered.map((c) => (
            <li key={c.id} className="convo-row">
              <div className="convo-row__main">
                <div className="convo-row__top">
                  <Link to={`/c/${c.id}`} className="convo-row__link">
                    Thread <span className="mono">{c.id.slice(0, 8)}</span>
                  </Link>
                  <StatusBadge status={c.status} />
                  {isStaff && (
                    <span className="badge badge--neutral">
                      Customer: <span className="mono">{c.customer_id}</span>
                    </span>
                  )}
                </div>
                <div className="convo-row__meta">
                  <span className="tabular">Started {new Date(c.created_at).toLocaleString()}</span>
                  <span aria-hidden="true">•</span>
                  <span className="mono">{c.id}</span>
                </div>
              </div>

              <div className="convo-row__actions">
                {c.status === 'open' && (
                  <button
                    type="button"
                    className="btn btn--secondary btn--sm"
                    disabled={closingId === c.id}
                    onClick={() => void closeConversation(c.id)}
                  >
                    {closingId === c.id ? 'Closing…' : 'Close'}
                  </button>
                )}
                <Link to={`/c/${c.id}`} className="btn btn--primary btn--sm">
                  {isStaff ? 'Inspect' : c.status === 'open' ? 'Open chat' : 'View'}
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
