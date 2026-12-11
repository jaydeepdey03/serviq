import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { AuthProvider } from '../AuthProvider'
import { tokenStore } from '../api'

function renderApp(initialPath = '/') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}

function makeSSEStream(events: Array<{ event: string; data: unknown }>) {
  const encoder = new TextEncoder()
  const payload = events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join('')
  return new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode(payload))
      controller.close()
    },
  })
}

describe('Serviq frontend aligned with backend', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    tokenStore.clear()
  })

  it('supports dev quick sign-in via /v1/dev/token and renders customer conversations', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/v1/dev/token') {
        return new Response(JSON.stringify({ access_token: 'tok-alice' }), { status: 200 })
      }
      if (url === '/v1/auth/me') {
        return new Response(JSON.stringify({ subject: 'cust_alice', role: 'customer' }), { status: 200 })
      }
      if (url === '/healthz') {
        return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
      }
      if (url === '/v1/conversations') {
        return new Response(
          JSON.stringify([
            {
              id: '11111111-1111-1111-1111-111111111111',
              customer_id: 'cust_alice',
              status: 'open',
              created_at: '2026-12-11T10:00:00Z',
            },
          ]),
          { status: 200 },
        )
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/login')
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: /developer quick sign-in/i }))
    await user.click(screen.getByRole('button', { name: /alice \(customer\)/i }))

    expect(await screen.findByRole('heading', { name: /conversations/i })).toBeInTheDocument()
    expect(await screen.findByText('11111111-1111-1111-1111-111111111111')).toBeInTheDocument()
    expect(await screen.findByText(/api connected/i)).toBeInTheDocument()
  })

  it('renders structured SSE tool results, citations, approval banners, and usage in Chat', async () => {
    tokenStore.set('tok-alice')
    let messages = [] as Array<{ role: string; content: string; intent: string | null }>

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url === '/v1/auth/me') {
        return new Response(JSON.stringify({ subject: 'cust_alice', role: 'customer' }), { status: 200 })
      }
      if (url === '/healthz') {
        return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
      }
      if (url === '/v1/conversations/conv-1' && (!init?.method || init.method === 'GET')) {
        return new Response(
          JSON.stringify({
            id: 'conv-1',
            status: 'open',
            tokens_used: messages.length ? 42 : 0,
            messages,
          }),
          { status: 200 },
        )
      }
      if (url === '/v1/conversations/conv-1/messages' && init?.method === 'POST') {
        messages = [
          { role: 'user', content: 'Cancel ORD-1002', intent: null },
          {
            role: 'assistant',
            content: 'Your cancellation request for order ORD-1002 was sent to a human for approval.',
            intent: 'cancel',
          },
        ]
        const stream = makeSSEStream([
          { event: 'intent', data: { label: 'cancel', confidence: 0.95 } },
          { event: 'tool_call', data: { name: 'get_order', args: { order_id: 'ORD-1002' } } },
          {
            event: 'tool_result',
            data: {
              tool: 'get_order',
              status: 'ok',
              data: {
                order_id: 'ORD-1002',
                status: 'placed',
                total: '120.00',
                currency: 'USD',
                items: ['1x Wireless Headphones'],
                placed_at: '2026-12-11T08:00:00Z',
              },
              message: '',
            },
          },
          { event: 'citation', data: { chunk_id: 'ch-1', title: 'Cancellation FAQ', alias: 'c1' } },
          {
            event: 'approval_required',
            data: {
              order_id: 'ORD-1002',
              state: 'pending_approval',
              reason: 'Awaiting human approval.',
              approval_id: 'appr-12345678',
            },
          },
          {
            event: 'token',
            data: { text: 'Your cancellation request for order ORD-1002 was sent to a human for approval.' },
          },
          {
            event: 'done',
            data: {
              answer: 'Your cancellation request for order ORD-1002 was sent to a human for approval.',
              status: 'pending_approval',
              intent: 'cancel',
              citations: ['c1'],
              usage: { prompt_tokens: 30, completion_tokens: 12, calls: 2 },
              trace_id: 'trace-abcdef123456',
            },
          },
        ])
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/c/conv-1')
    const user = userEvent.setup()

    const box = await screen.findByLabelText('Message')
    await user.type(box, 'Cancel ORD-1002')
    await user.click(screen.getByRole('button', { name: /send/i }))

    expect(await screen.findByText(/Order ORD-1002/)).toBeInTheDocument()
    expect(screen.getByText(/USD 120\.00/)).toBeInTheDocument()
    expect(screen.getByText(/1x Wireless Headphones/)).toBeInTheDocument()
    expect(screen.getByText(/Cancellation FAQ/)).toBeInTheDocument()
    expect(screen.getByText(/Human approval required/i)).toBeInTheDocument()
    expect(await screen.findByText(/42 \/ 50,000 tokens/)).toBeInTheDocument()
  })

  it('allows staff to approve or reject pending approvals and records session outcome', async () => {
    tokenStore.set('tok-agent')
    let pending = [
      {
        id: 'appr-1',
        tool_call_id: 'tc-987654321',
        action: 'initiate_refund',
        args: { order_id: 'ORD-1001', reason: 'Damaged box' },
        status: 'pending',
        requested_at: '2026-12-11T09:00:00Z',
        expires_at: '2026-12-12T09:00:00Z',
        decided_by: null,
        reason: null,
      },
    ]

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url === '/v1/auth/me') {
        return new Response(JSON.stringify({ subject: 'agent_1', role: 'agent' }), { status: 200 })
      }
      if (url === '/healthz') {
        return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
      }
      if (url === '/v1/approvals') {
        return new Response(JSON.stringify(pending), { status: 200 })
      }
      if (url === '/v1/approvals/appr-1/decision' && init?.method === 'POST') {
        const body = JSON.parse(String(init.body)) as { approve: boolean; reason: string | null }
        const decided = {
          ...pending[0],
          status: body.approve ? 'approved' : 'rejected',
          decided_by: 'agent_1',
          reason: body.reason,
        }
        pending = []
        return new Response(JSON.stringify(decided), { status: 200 })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/approvals')
    const user = userEvent.setup()

    expect(await screen.findByText(/Order ORD-1001/)).toBeInTheDocument()
    expect(screen.getByText(/Damaged box/)).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Reason for rejecting initiate_refund/i), 'Missing photo')
    await user.click(screen.getByRole('button', { name: /^reject$/i }))

    expect(await screen.findByText(/Decided this session/i)).toBeInTheDocument()
    expect(screen.getByText(/Outcome note: Missing photo/)).toBeInTheDocument()
    expect(screen.getByText(/No pending approvals/i)).toBeInTheDocument()
  })

  it('restricts document uploads to .md, .txt, .pdf and confirms deletion for admins', async () => {
    tokenStore.set('tok-admin')
    let docs = [{ id: 'doc-1', title: 'returns_policy', source: 'returns_policy.md' }]

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url === '/v1/auth/me') {
        return new Response(JSON.stringify({ subject: 'admin_1', role: 'admin' }), { status: 200 })
      }
      if (url === '/healthz') {
        return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
      }
      if (url === '/v1/documents' && (!init?.method || init.method === 'GET')) {
        return new Response(JSON.stringify(docs), { status: 200 })
      }
      if (url === '/v1/documents/doc-1' && init?.method === 'DELETE') {
        docs = []
        return new Response(null, { status: 204 })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/documents')
    const user = userEvent.setup({ applyAccept: false })

    expect(await screen.findByText('returns_policy')).toBeInTheDocument()
    const fileInput = screen.getByLabelText('Document file') as HTMLInputElement
    expect(fileInput.accept).toBe('.md,.txt,.pdf')

    const badFile = new File(['hello'], 'notes.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })
    await user.upload(fileInput, badFile)
    expect(await screen.findByRole('alert')).toHaveTextContent(/Allowed formats: \.md, \.txt, \.pdf/i)

    await user.click(screen.getByRole('button', { name: /^delete$/i }))
    await user.click(screen.getByRole('button', { name: /confirm delete/i }))

    await waitFor(() => {
      expect(screen.queryByText('returns_policy')).not.toBeInTheDocument()
    })
  })

  it('displays LLM rate-limit / outage SSE errors on the UI with a Retry button', async () => {
    tokenStore.set('tok-alice')
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url === '/v1/auth/me') {
        return new Response(JSON.stringify({ subject: 'cust_alice', role: 'customer' }), { status: 200 })
      }
      if (url === '/healthz') {
        return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
      }
      if (url === '/v1/conversations/conv-err' && (!init?.method || init.method === 'GET')) {
        return new Response(
          JSON.stringify({ id: 'conv-err', status: 'open', tokens_used: 0, messages: [] }),
          { status: 200 },
        )
      }
      if (url === '/v1/conversations/conv-err/messages' && init?.method === 'POST') {
        const stream = makeSSEStream([
          { event: 'intent', data: { label: 'refund', confidence: 0.9 } },
          {
            event: 'error',
            data: {
              code: 'rate_limit',
              message: 'The AI service is currently rate-limited. Please wait a moment and try again.',
            },
          },
        ])
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        })
      }
      return new Response('not found', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/c/conv-err')
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Message'), 'Refund ORD-1001')
    await user.click(screen.getByRole('button', { name: /send/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('rate_limit')
    expect(alert).toHaveTextContent(/currently rate-limited/i)
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument()
  })
})
