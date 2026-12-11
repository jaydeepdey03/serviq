import { Link } from 'react-router-dom'
import type { ToolResultData } from '../api'
import { formatAction, formatIntent, type TurnTrace } from '../utils/format'
import { StatusBadge } from './Badges'
import {
  AlertIcon,
  CheckShieldIcon,
  ChevronDownIcon,
  DocIcon,
  PackageIcon,
  TicketIcon,
  TruckIcon,
} from './Icons'

function formatMaybeDate(val: unknown): string {
  if (typeof val !== 'string' || !val) return '—'
  const d = new Date(val)
  return Number.isNaN(d.getTime()) ? val : d.toLocaleString()
}

function ToolResultCard({ result }: { result: ToolResultData }) {
  const data = result.data ?? {}

  if (result.tool === 'get_order' && result.status === 'ok') {
    const items = Array.isArray(data.items) ? data.items.map(String) : []
    return (
      <div className="tool-card">
        <div className="tool-card__head">
          <span className="tool-card__title">
            <PackageIcon size={15} />
            <span>Order {String(data.order_id ?? '')}</span>
          </span>
          <StatusBadge status={String(data.status ?? 'ok')} />
        </div>
        <div className="tool-card__grid">
          <div>
            <span className="kv__label">Total</span>
            <span className="kv__val tabular">
              {String(data.currency ?? 'USD')} {String(data.total ?? '—')}
            </span>
          </div>
          <div>
            <span className="kv__label">Placed</span>
            <span className="kv__val tabular">{formatMaybeDate(data.placed_at)}</span>
          </div>
          {items.length > 0 && (
            <div>
              <span className="kv__label">Items</span>
              <span className="kv__val">{items.join(', ')}</span>
            </div>
          )}
        </div>
      </div>
    )
  }

  if (result.tool === 'check_delivery' && result.status === 'ok') {
    return (
      <div className="tool-card">
        <div className="tool-card__head">
          <span className="tool-card__title">
            <TruckIcon size={15} />
            <span>Delivery for {String(data.order_id ?? '')}</span>
          </span>
          <StatusBadge status={String(data.status ?? 'ok')} />
        </div>
        <div className="tool-card__grid">
          <div>
            <span className="kv__label">Carrier</span>
            <span className="kv__val">{data.carrier ? String(data.carrier) : 'Not assigned'}</span>
          </div>
          <div>
            <span className="kv__label">Tracking</span>
            <span className="kv__val mono">
              {data.tracking_number ? String(data.tracking_number) : '—'}
            </span>
          </div>
          <div>
            <span className="kv__label">
              {data.delivered_at ? 'Delivered at' : 'Estimated delivery'}
            </span>
            <span className="kv__val tabular">
              {formatMaybeDate(data.delivered_at ?? data.estimated_delivery)}
            </span>
          </div>
        </div>
      </div>
    )
  }

  if (result.tool === 'check_refund_eligibility' && result.status === 'ok') {
    const eligible = Boolean(data.eligible)
    return (
      <div className="tool-card">
        <div className="tool-card__head">
          <span className="tool-card__title">
            <CheckShieldIcon size={15} />
            <span>Refund check · {String(data.order_id ?? '')}</span>
          </span>
          <span className={`badge ${eligible ? 'badge--success' : 'badge--danger'}`}>
            {eligible ? 'Eligible' : 'Ineligible'}
          </span>
        </div>
        <div style={{ color: 'var(--text-muted)' }}>
          <span className="mono">{String(data.code ?? '')}</span> — {String(data.reason ?? '')}
        </div>
      </div>
    )
  }

  if (result.tool === 'create_ticket' && result.status === 'ok') {
    return (
      <div className="tool-card">
        <div className="tool-card__head">
          <span className="tool-card__title">
            <TicketIcon size={15} />
            <span>Support ticket created</span>
          </span>
          <StatusBadge status={String(data.status ?? 'open')} />
        </div>
        <div>
          <span className="kv__label">Ticket reference</span>
          <span className="kv__val mono">{String(data.ticket_id ?? '')}</span>
        </div>
      </div>
    )
  }

  return (
    <div className="tool-card">
      <div className="tool-card__head">
        <span className="tool-card__title">{formatAction(result.tool)}</span>
        <StatusBadge status={result.status} />
      </div>
      {(result.message || typeof data.reason === 'string') && (
        <div style={{ color: 'var(--text-muted)' }}>{result.message || String(data.reason)}</div>
      )}
    </div>
  )
}

export function AgentTurnDetails({
  trace,
  isStaff,
  live,
}: {
  trace: TurnTrace
  isStaff: boolean
  live?: boolean
}) {
  const hasAny =
    Boolean(trace.guardrail?.length) ||
    Boolean(trace.intent) ||
    trace.toolCalls.length > 0 ||
    trace.toolResults.length > 0 ||
    Boolean(trace.approvalRequired) ||
    trace.citations.length > 0 ||
    Boolean(trace.done)

  if (!hasAny) return null

  return (
    <div className="trace-block">
      {trace.guardrail && trace.guardrail.length > 0 && (
        <div className="alert alert--warning" role="status">
          <AlertIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Blocked by input guardrail</strong>
            <div style={{ fontSize: '0.8rem', marginTop: 2 }}>
              Reasons: <span className="mono">{trace.guardrail.join(', ')}</span>
            </div>
          </div>
        </div>
      )}

      {trace.toolResults.map((res, idx) => (
        <ToolResultCard key={`${res.tool}-${idx}`} result={res} />
      ))}

      {trace.approvalRequired && (
        <div className="alert alert--info" role="status">
          <CheckShieldIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <strong>Human approval required</strong> for order{' '}
            <span className="mono">{trace.approvalRequired.order_id}</span>
            {trace.approvalRequired.approval_id && (
              <span className="mono" style={{ marginLeft: 6, opacity: 0.8 }}>
                ({trace.approvalRequired.approval_id.slice(0, 8)})
              </span>
            )}
            <div style={{ fontSize: '0.8rem', marginTop: 2 }}>
              {isStaff ? (
                <Link to="/approvals">Review in Approvals queue →</Link>
              ) : (
                'Use Refresh above after an agent reviews your request to see the decision update.'
              )}
            </div>
          </div>
        </div>
      )}

      {trace.citations.length > 0 && (
        <div className="citations-row" aria-label="Policy citations">
          {trace.citations.map((c) => (
            <span key={`${c.alias}-${c.chunk_id}`} className="citation-chip" title={`Chunk ${c.chunk_id}`}>
              <DocIcon size={13} />
              <span className="citation-chip__alias">[{c.alias}]</span>
              <span>{c.title}</span>
            </span>
          ))}
        </div>
      )}

      {(trace.intent || trace.toolCalls.length > 0 || trace.done) && (
        <details className="trace-details" open={live && trace.toolCalls.length > 0}>
          <summary>
            <span>
              Agent trace
              {trace.intent
                ? ` · ${formatIntent(trace.intent.label)} (${Math.round(trace.intent.confidence * 100)}%)`
                : ''}
              {trace.toolCalls.length > 0
                ? ` · ${trace.toolCalls.length} tool${trace.toolCalls.length > 1 ? 's' : ''}`
                : ''}
            </span>
            <ChevronDownIcon size={14} />
          </summary>

          <div className="trace-steps">
            {trace.intent && (
              <div className="trace-step">
                <span>Classified intent</span>
                <span className="mono">
                  {trace.intent.label} ({Math.round(trace.intent.confidence * 100)}%)
                </span>
              </div>
            )}

            {trace.toolCalls.map((call, idx) => (
              <div key={`${call.name}-${idx}`} className="trace-step">
                <span>Tool call: {call.name}</span>
                <span className="mono">{JSON.stringify(call.args)}</span>
              </div>
            ))}

            {trace.done && (
              <div className="trace-step">
                <span>
                  Outcome: <span className="mono">{trace.done.status}</span>
                  {trace.done.trace_id ? (
                    <>
                      {' '}
                      · trace <span className="mono">{trace.done.trace_id.slice(0, 12)}</span>
                    </>
                  ) : null}
                </span>
                <span className="mono tabular">
                  {trace.done.usage.prompt_tokens + trace.done.usage.completion_tokens} tokens (
                  {trace.done.usage.calls} LLM call{trace.done.usage.calls === 1 ? '' : 's'})
                </span>
              </div>
            )}
          </div>
        </details>
      )}
    </div>
  )
}
