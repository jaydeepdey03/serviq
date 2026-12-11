import { formatIntent } from '../utils/format'

const STATUS_LABELS: Record<string, string> = {
  open: 'Open',
  closed: 'Closed',
  pending: 'Pending review',
  pending_approval: 'Pending approval',
  approved: 'Approved',
  rejected: 'Rejected',
  expired: 'Expired',
  ok: 'Completed',
  denied: 'Denied',
  not_found: 'Not found',
  error: 'Error',
  answered: 'Answered',
  escalated: 'Escalated',
  blocked: 'Blocked',
  placed: 'Placed',
  shipped: 'Shipped',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
  refunded: 'Refunded',
}

const STATUS_TONE: Record<string, string> = {
  open: 'success',
  approved: 'success',
  ok: 'success',
  delivered: 'success',
  answered: 'success',
  pending: 'warning',
  pending_approval: 'warning',
  placed: 'info',
  shipped: 'info',
  escalated: 'warning',
  rejected: 'danger',
  denied: 'danger',
  error: 'danger',
  blocked: 'danger',
  cancelled: 'neutral',
  refunded: 'info',
  expired: 'neutral',
  closed: 'neutral',
  not_found: 'neutral',
}

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONE[status] ?? 'neutral'
  return <span className={`badge badge--${tone}`}>{STATUS_LABELS[status] ?? status}</span>
}

export function IntentBadge({ intent, confidence }: { intent: string; confidence?: number }) {
  return (
    <span className="badge badge--violet">
      {formatIntent(intent)}
      {confidence !== undefined && <span className="badge__sub">{Math.round(confidence * 100)}%</span>}
    </span>
  )
}

export function RoleBadge({ role }: { role: string }) {
  const tone = role === 'admin' ? 'violet' : role === 'agent' ? 'info' : 'neutral'
  return <span className={`badge badge--${tone}`}>{role}</span>
}
