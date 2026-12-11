import { parseSSE, type SSEEvent } from './sse'

const TOKEN_KEY = 'serviq.token'

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export type Me = { subject: string; role: 'customer' | 'agent' | 'admin' }
export type ConversationSummary = { id: string; customer_id: string; status: string; created_at: string }
export type ChatMessage = { role: string; content: string; intent: string | null }
export type Conversation = { id: string; status: string; tokens_used: number; messages: ChatMessage[] }
export type Approval = {
  id: string
  tool_call_id: string
  action: string
  args: Record<string, unknown>
  status: string
  requested_at: string
  expires_at: string
  decided_by: string | null
  reason: string | null
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail)
  }
  return res
}

const json = async <T>(path: string, init?: RequestInit): Promise<T> => (await request(path, init)).json()

export const api = {
  login: (email: string, password: string) =>
    json<{ access_token: string }>('/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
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
  async *sendMessage(id: string, content: string): AsyncGenerator<SSEEvent> {
    const res = await request(`/v1/conversations/${id}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
    if (!res.body) throw new ApiError(500, 'empty response stream')
    yield* parseSSE(res.body)
  },
}
