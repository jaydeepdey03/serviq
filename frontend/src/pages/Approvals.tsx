import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError, api, type Approval } from '../api'
import { StatusBadge } from '../components/Badges'
import { formatAction } from '../utils/format'
import { AlertIcon, CheckShieldIcon, ClockIcon, RefreshIcon } from '../components/Icons'

function expiryLabel(expiresAt: string): { text: string; expired: boolean } {
  const target = new Date(expiresAt).getTime()
  const diffMs = target - Date.now()
  if (Number.isNaN(target)) return { text: expiresAt, expired: false }
  if (diffMs <= 0) return { text: 'Expired', expired: true }
  const mins = Math.floor(diffMs / 60_000)
  if (mins < 60) return { text: `${mins}m left`, expired: false }
  const hours = Math.floor(mins / 60)
  return { text: `${hours}h ${mins % 60}m left`, expired: false }
}

export default function Approvals() {
  const [items, setItems] = useState<Approval[] | null>(null)
  const [recent, setRecent] = useState<Approval[]>([])
  const [error, setError] = useState<string | null>(null)
  const [reasons, setReasons] = useState<Record<string, string>>({})
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    const data = await api.listApprovals()
    setItems(data)
  }, [])

  useEffect(() => {
    let active = true
    api
      .listApprovals()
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

  async function decide(id: string, approve: boolean, reason?: string) {
    setError(null)
    setBusyId(id)
    try {
      const updated = await api.decide(id, approve, reason?.trim() || undefined)
      setRecent((prev) => [updated, ...prev.filter((item) => item.id !== updated.id)])
      setReasons((prev) => {
        const next = { ...prev }
        delete next[id]
        return next
      })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : (e as Error).message)
    } finally {
      setBusyId(null)
      await load().catch(() => undefined)
    }
  }

  function handleReject(e: FormEvent, id: string) {
    e.preventDefault()
    void decide(id, false, reasons[id])
  }

  return (
    <section>
      <div className="page-header">
        <div>
          <h1 className="page-header__title">Approvals Queue</h1>
          <p className="page-header__sub">
            Review high-impact order cancellations and refunds. Approved actions re-check order eligibility at execution time.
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
        </div>
      </div>

      {error && (
        <div className="alert alert--danger" role="alert" style={{ marginBottom: '1rem' }}>
          <AlertIcon size={17} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {items === null && !error && (
        <div className="panel panel--padded empty-state">
          <div className="spinner" style={{ margin: '0 auto 0.75rem' }} aria-hidden="true" />
          <p>Loading pending approvals…</p>
        </div>
      )}

      {items && items.length === 0 && (
        <div className="panel empty-state">
          <div className="empty-state__icon">
            <CheckShieldIcon size={20} />
          </div>
          <h3>No pending approvals</h3>
          <p>All customer cancellation and refund requests have been reviewed.</p>
        </div>
      )}

      {items && items.length > 0 && (
        <ul className="list-stack">
          {items.map((a) => {
            const expiry = expiryLabel(a.expires_at)
            const customerReason = typeof a.args.reason === 'string' && a.args.reason.trim() ? a.args.reason : null
            const isBusy = busyId === a.id
            return (
              <li key={a.id} className="approval-card">
                <div className="approval-card__head">
                  <div className="approval-card__title">
                    <span>{formatAction(a.action)}</span>
                    <span className="badge badge--info mono">Order {String(a.args.order_id ?? '—')}</span>
                    <StatusBadge status={a.status} />
                  </div>
                  <span className={`badge ${expiry.expired ? 'badge--danger' : 'badge--warning'} tabular`}>
                    <ClockIcon size={12} />
                    <span>{expiry.text}</span>
                  </span>
                </div>

                <div className="approval-card__meta">
                  <div>
                    <span className="kv__label">Requested</span>
                    <span className="kv__val tabular">{new Date(a.requested_at).toLocaleString()}</span>
                  </div>
                  <div>
                    <span className="kv__label">Expires</span>
                    <span className="kv__val tabular">{new Date(a.expires_at).toLocaleString()}</span>
                  </div>
                  <div>
                    <span className="kv__label">Tool call ID</span>
                    <span className="kv__val mono">{a.tool_call_id.slice(0, 12)}</span>
                  </div>
                  {customerReason && (
                    <div>
                      <span className="kv__label">Request reason</span>
                      <span className="kv__val">{customerReason}</span>
                    </div>
                  )}
                </div>

                <div className="approval-card__actions">
                  <button
                    type="button"
                    className="btn btn--success"
                    disabled={isBusy}
                    onClick={() => void decide(a.id, true)}
                  >
                    {isBusy ? 'Processing…' : 'Approve & Execute'}
                  </button>

                  <form className="reject-form" onSubmit={(e) => handleReject(e, a.id)}>
                    <input
                      className="input"
                      aria-label={`Reason for rejecting ${a.action}`}
                      maxLength={500}
                      placeholder="Optional rejection reason (max 500 chars)"
                      value={reasons[a.id] ?? ''}
                      onChange={(e) => setReasons((r) => ({ ...r, [a.id]: e.target.value }))}
                      disabled={isBusy}
                    />
                    <button type="submit" className="btn btn--danger" disabled={isBusy}>
                      Reject
                    </button>
                  </form>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {recent.length > 0 && (
        <>
          <h2 className="section-title">Decided this session</h2>
          <ul className="list-stack">
            {recent.map((a) => (
              <li key={a.id} className="approval-card">
                <div className="approval-card__head">
                  <div className="approval-card__title">
                    <span>{formatAction(a.action)}</span>
                    <span className="badge badge--neutral mono">Order {String(a.args.order_id ?? '—')}</span>
                    <StatusBadge status={a.status} />
                  </div>
                  {a.decided_by && (
                    <span className="mono" style={{ fontSize: '0.78rem', color: 'var(--text-faint)' }}>
                      by {a.decided_by}
                    </span>
                  )}
                </div>
                {a.reason && (
                  <p style={{ margin: 0, fontSize: '0.86rem', color: 'var(--text-muted)' }}>
                    Outcome note: {a.reason}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
