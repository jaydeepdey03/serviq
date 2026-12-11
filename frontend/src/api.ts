import { parseSSE, type SSEEvent } from './sse'

const TOKEN_KEY = 'serviq.token'

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number
  code?: string
  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export type Role = 'customer' | 'agent' | 'admin'
export type Me = { subject: string; role: Role }

export type IntentLabel =
  | 'order_status'
  | 'refund'
  | 'cancel'
  | 'policy_question'
  | 'human_request'
  | 'other'

export type ConversationStatus = 'open' | 'closed'

export type ConversationSummary = {
  id: string
  customer_id: string
  status: ConversationStatus | string
  created_at: string
}

export type ChatMessage = {
  role: 'user' | 'assistant' | string
  content: string
  intent: IntentLabel | string | null
}

export type Conversation = {
  id: string
  status: ConversationStatus | string
  tokens_used: number
  messages: ChatMessage[]
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired'

export type Approval = {
  id: string
  tool_call_id: string
  action: 'initiate_cancellation' | 'initiate_refund' | string
  args: Record<string, unknown>
  status: ApprovalStatus | string
  requested_at: string
  expires_at: string
  decided_by: string | null
  reason: string | null
}

export type Document = { id: string; title: string; source: string }

export type HealthStatus = { status: string }

// ---- SSE event payloads emitted by SupportAgent ----
export type GuardrailData = { reasons: string[] }
export type IntentData = { label: IntentLabel; confidence: number }
export type ToolCallData = { name: string; args: Record<string, unknown> }
export type ToolOutcomeStatus = 'ok' | 'pending_approval' | 'denied' | 'not_found' | 'error'
export type ToolResultData = {
  tool: string
  status: ToolOutcomeStatus
  data: Record<string, unknown>
  message: string
}
export type ApprovalRequiredData = {
  order_id: string
  state: string
  reason: string
  approval_id?: string
}
export type CitationData = { chunk_id: string; title: string; alias: string }
export type TokenData = { text: string }
export type DoneData = {
  answer: string
  status: 'answered' | 'pending_approval' | 'escalated' | 'blocked' | string
  intent: IntentLabel | null
  citations: string[]
  usage: { prompt_tokens: number; completion_tokens: number; calls: number }
  trace_id?: string
}
export type ErrorData = { message: string; code?: string }

export type TypedSSEEvent =
  | { event: 'guardrail'; data: GuardrailData }
  | { event: 'intent'; data: IntentData }
  | { event: 'tool_call'; data: ToolCallData }
  | { event: 'tool_result'; data: ToolResultData }
  | { event: 'approval_required'; data: ApprovalRequiredData }
  | { event: 'citation'; data: CitationData }
  | { event: 'token'; data: TokenData }
  | { event: 'done'; data: DoneData }
  | { event: 'error'; data: ErrorData }
  | SSEEvent

let onUnauthorized: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    let code: string | undefined
    try {
      const problem = (await res.json()) as { detail?: string; title?: string }
      detail = problem.detail ?? detail
      code = problem.title
    } catch {
      /* non-JSON error body */
    }
    if (res.status === 401 && token) {
      onUnauthorized?.()
    }
    throw new ApiError(res.status, detail, code)
  }
  return res
}

const json = async <T>(path: string, init?: RequestInit): Promise<T> => (await request(path, init)).json()

export const api = {
  healthz: () => json<HealthStatus>('/healthz'),
  register: (email: string, password: string) =>
    json<{ access_token: string; expires_in?: number }>('/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  login: (email: string, password: string) =>
    json<{ access_token: string; expires_in?: number }>('/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  devToken: (subject: string, role: Role) =>
    json<{ access_token: string }>('/v1/dev/token', {
      method: 'POST',
      body: JSON.stringify({ subject, role }),
    }),
  me: () => json<Me>('/v1/auth/me'),
  listConversations: () => json<ConversationSummary[]>('/v1/conversations'),
  createConversation: () => json<{ id: string }>('/v1/conversations', { method: 'POST' }),
  getConversation: (id: string) => json<Conversation>(`/v1/conversations/${id}`),
  closeConversation: (id: string) =>
    json<{ id: string; status: string }>(`/v1/conversations/${id}/close`, { method: 'POST' }),
  listApprovals: () => json<Approval[]>('/v1/approvals'),
  decide: (id: string, approve: boolean, reason?: string) =>
    json<Approval>(`/v1/approvals/${id}/decision`, {
      method: 'POST',
      body: JSON.stringify({ approve, reason: reason || null }),
    }),
  listDocuments: () => json<Document[]>('/v1/documents'),
  uploadDocument: async (file: File): Promise<Document> => {
    const form = new FormData()
    form.set('file', file)
    return json<Document>('/v1/documents', { method: 'POST', body: form })
  },
  deleteDocument: async (id: string): Promise<void> => {
    await request(`/v1/documents/${id}`, { method: 'DELETE' })
  },
  async *sendMessage(id: string, content: string): AsyncGenerator<TypedSSEEvent> {
    const res = await request(`/v1/conversations/${id}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
    if (!res.body) throw new ApiError(500, 'empty response stream')
    yield* parseSSE(res.body) as AsyncGenerator<TypedSSEEvent>
  },
}
