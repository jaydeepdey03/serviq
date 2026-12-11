import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ApiError,
  api,
  type ApprovalRequiredData,
  type ChatMessage,
  type CitationData,
  type Conversation,
  type DoneData,
  type IntentData,
  type ToolCallData,
  type ToolResultData,
} from '../api'
import { useAuth } from '../authContext'
import { AgentTurnDetails } from '../components/AgentTurnDetails'
import { emptyTrace, type TurnTrace } from '../utils/format'
import { IntentBadge, StatusBadge } from '../components/Badges'
import { AlertIcon, ArrowLeftIcon, RefreshIcon, SendIcon, SparkleIcon } from '../components/Icons'

const MAX_MESSAGE_CHARS = 4000
const TOKEN_BUDGET = 50_000

const STARTER_PROMPTS = [
  'What is your return and refund policy?',
  'Check the status of order ORD-1002',
  'Track delivery for order ORD-1001',
  'I would like to cancel order ORD-1002',
  'Check refund eligibility for ORD-1003',
]

export default function Chat() {
  const { id = '' } = useParams()
  const { me } = useAuth()
  const [convo, setConvo] = useState<Conversation | null>(null)
  const [draft, setDraft] = useState('')
  const [streaming, setStreaming] = useState<string | null>(null)
  const [liveTrace, setLiveTrace] = useState<TurnTrace | null>(null)
  const [tracesByMsg, setTracesByMsg] = useState<Record<number, TurnTrace>>({})
  const [error, setError] = useState<{ message: string; code?: string } | null>(null)
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null)
  const [closing, setClosing] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const endRef = useRef<HTMLDivElement | null>(null)

  const reload = useCallback(() => api.getConversation(id).then(setConvo), [id])

  useEffect(() => {
    let active = true
    api
      .getConversation(id)
      .then((data) => {
        if (!active) return
        setTracesByMsg({})
        setLiveTrace(null)
        setError(null)
        setConvo(data)
      })
      .catch((e: Error) => {
        if (active) setError({ message: e.message })
      })
    return () => {
      active = false
    }
  }, [id])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [convo?.messages.length, streaming])

  const closed = convo?.status === 'closed'
  const tokensUsed = convo?.tokens_used ?? 0
  const budgetExhausted = tokensUsed >= TOKEN_BUDGET
  const isStaff = me !== null && me.role !== 'customer'
  const canPost = me?.role === 'customer' && !closed && !budgetExhausted
  const canClose = me !== null && !closed
  const overCharLimit = draft.length > MAX_MESSAGE_CHARS

  async function submitText(rawContent: string) {
    const content = rawContent.trim()
    if (!content || streaming !== null || !canPost) return
    if (content.length > MAX_MESSAGE_CHARS) {
      setError({
        message: `Message exceeds the ${MAX_MESSAGE_CHARS.toLocaleString()} character input guardrail limit.`,
      })
      return
    }

    const expectedAssistantIdx = (convo?.messages.length ?? 0) + 1
    setDraft('')
    setError(null)
    setLastFailedMessage(null)
    setStreaming('')
    const trace = emptyTrace()
    setLiveTrace(trace)
    setConvo((c) => c && { ...c, messages: [...c.messages, { role: 'user', content, intent: null }] })

    let failed = false
    try {
      for await (const ev of api.sendMessage(id, content)) {
        if (ev.event === 'token') {
          const d = ev.data as { text?: string }
          setStreaming((s) => (s ?? '') + String(d.text ?? ''))
          // Yield a frame so React paints chunks progressively even when coalesced in one read.
          await new Promise<void>((resolve) => setTimeout(resolve, 16))
        } else if (ev.event === 'guardrail') {
          const d = ev.data as { reasons?: string[] }
          trace.guardrail = d.reasons ?? []
          setLiveTrace({ ...trace })
        } else if (ev.event === 'intent') {
          trace.intent = ev.data as IntentData
          setLiveTrace({ ...trace })
        } else if (ev.event === 'tool_call') {
          trace.toolCalls = [...trace.toolCalls, ev.data as ToolCallData]
          setLiveTrace({ ...trace })
        } else if (ev.event === 'tool_result') {
          trace.toolResults = [...trace.toolResults, ev.data as ToolResultData]
          setLiveTrace({ ...trace })
        } else if (ev.event === 'approval_required') {
          trace.approvalRequired = ev.data as ApprovalRequiredData
          setLiveTrace({ ...trace })
        } else if (ev.event === 'citation') {
          trace.citations = [...trace.citations, ev.data as CitationData]
          setLiveTrace({ ...trace })
        } else if (ev.event === 'done') {
          trace.done = ev.data as DoneData
          setLiveTrace({ ...trace })
        } else if (ev.event === 'error') {
          failed = true
          const d = ev.data as { message?: string; code?: string }
          setError({ message: String(d.message ?? 'Agent turn failed.'), code: d.code })
          setLastFailedMessage(content)
        }
      }
      if (!failed) {
        setTracesByMsg((prev) => ({ ...prev, [expectedAssistantIdx]: { ...trace } }))
      }
    } catch (err) {
      setLastFailedMessage(content)
      if (err instanceof ApiError) {
        setError({ message: err.message, code: err.code })
      } else {
        setError({ message: (err as Error).message })
      }
    } finally {
      setStreaming(null)
      setLiveTrace(null)
      await reload().catch(() => undefined)
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    void submitText(draft)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void submitText(draft)
    }
  }

  async function refresh() {
    setRefreshing(true)
    setError(null)
    try {
      await reload()
    } catch (err) {
      setError({ message: (err as Error).message })
    } finally {
      setRefreshing(false)
    }
  }

  async function close() {
    setClosing(true)
    setError(null)
    try {
      await api.closeConversation(id)
      await reload()
    } catch (err) {
      setError({ message: (err as Error).message })
    } finally {
      setClosing(false)
    }
  }

  const rows: ChatMessage[] = convo?.messages ?? []
  const pct = Math.min(100, Math.round((tokensUsed / TOKEN_BUDGET) * 100))

  return (
    <section className="chat-shell">
      <header className="chat-header">
        <div className="chat-header__left">
          <Link to="/" className="btn btn--ghost btn--icon" title="Back to conversations">
            <ArrowLeftIcon size={18} />
            <span className="sr-only">Back to conversations</span>
          </Link>
          <div>
            <h1 className="chat-header__title">
              <span>Conversation</span>
              <span className="mono" style={{ color: 'var(--text-faint)', fontWeight: 500 }}>
                {id.slice(0, 8)}
              </span>
              {convo && <StatusBadge status={convo.status} />}
            </h1>
            <div className="chat-header__meta">
              <div className="token-meter" title="Conversation token budget (default 50,000)">
                <div className="token-meter__bar" aria-hidden="true">
                  <div
                    className={`token-meter__fill ${
                      pct >= 100 ? 'token-meter__fill--full' : pct >= 80 ? 'token-meter__fill--warn' : ''
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="tabular">
                  {tokensUsed.toLocaleString()} / {TOKEN_BUDGET.toLocaleString()} tokens
                </span>
              </div>
              <span aria-hidden="true">•</span>
              <span>{rows.length} messages</span>
            </div>
          </div>
        </div>

        <div className="page-header__actions">
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={refresh}
            disabled={refreshing || streaming !== null}
          >
            <RefreshIcon size={15} />
            <span>{refreshing ? 'Refreshing…' : 'Refresh'}</span>
          </button>
          {canClose && (
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              onClick={close}
              disabled={closing || streaming !== null}
              title="Closes thread and expires any pending human approvals"
            >
              {closing ? 'Closing…' : 'Close conversation'}
            </button>
          )}
        </div>
      </header>

      {isStaff && (
        <div className="alert alert--info" role="status">
          <AlertIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            Staff view — only the customer who owns this conversation can send new messages. You can inspect the transcript or close the thread.
          </span>
        </div>
      )}

      {closed && (
        <div className="alert alert--warning" role="status">
          <AlertIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>This conversation is closed. Any pending approvals associated with it were expired.</span>
        </div>
      )}

      {budgetExhausted && !closed && (
        <div className="alert alert--danger" role="alert">
          <AlertIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>Conversation token budget ({TOKEN_BUDGET.toLocaleString()}) exhausted. Start a new conversation to continue.</span>
        </div>
      )}

      {error && (
        <div
          className="alert alert--danger"
          role="alert"
          style={{ alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' }}
        >
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.6rem' }}>
            <AlertIcon size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              {error.code && (
                <span className="badge badge--danger mono" style={{ marginRight: '0.5rem' }}>
                  {error.code}
                </span>
              )}
              <span>{error.message}</span>
            </div>
          </div>
          {lastFailedMessage && canPost && (
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              disabled={streaming !== null}
              onClick={() => void submitText(lastFailedMessage)}
            >
              Retry
            </button>
          )}
        </div>
      )}

      <div className="chat-stream">
        {convo === null && !error && (
          <div className="empty-state">
            <div className="spinner" style={{ margin: '0 auto 0.75rem' }} aria-hidden="true" />
            <p>Loading conversation…</p>
          </div>
        )}

        {convo !== null && rows.length === 0 && streaming === null && (
          <div className="empty-state">
            <div className="empty-state__icon">
              <SparkleIcon size={20} />
            </div>
            <h3>How can Serviq help today?</h3>
            <p>
              Ask about orders, delivery tracking, cancellation or refund requests, or store policies.
            </p>
            {canPost && (
              <div className="starter-grid">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-chip"
                    onClick={() => void submitText(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {(rows.length > 0 || streaming !== null) && (
          <ul className="messages-list">
            {rows.map((m, i) => {
              const isUser = m.role === 'user'
              const isApprovalUpdate = !isUser && m.content.startsWith('Update: ')
              const trace = tracesByMsg[i]
              return (
                <li
                  key={i}
                  className={`msg ${isUser ? 'msg--user' : 'msg--assistant'} ${isApprovalUpdate ? 'msg--update' : ''}`}
                >
                  <div className="msg__header">
                    <span className="msg__author">
                      {isUser ? 'Customer' : isApprovalUpdate ? 'Approval update' : 'Serviq Assistant'}
                    </span>
                    {!isUser && m.intent && <IntentBadge intent={m.intent} />}
                  </div>
                  <div className="msg__bubble">{m.content}</div>
                  {!isUser && trace && <AgentTurnDetails trace={trace} isStaff={isStaff} />}
                </li>
              )
            })}

            {streaming !== null && (
              <li className="msg msg--assistant" aria-live="polite">
                <div className="msg__header">
                  <span className="msg__author">Serviq Assistant</span>
                  {liveTrace?.intent && (
                    <IntentBadge intent={liveTrace.intent.label} confidence={liveTrace.intent.confidence} />
                  )}
                </div>
                <div className="msg__bubble">
                  {streaming || 'Thinking…'}
                  <span className="streaming-cursor" aria-hidden="true" />
                </div>
                {liveTrace && <AgentTurnDetails trace={liveTrace} isStaff={isStaff} live />}
              </li>
            )}
          </ul>
        )}
        <div ref={endRef} />
      </div>

      {canPost && (
        <form className="composer" onSubmit={onSubmit}>
          <textarea
            className="composer__input"
            aria-label="Message"
            placeholder="Ask about an order (e.g. ORD-1001), delivery, refund, or policy… (Enter to send, Shift+Enter for newline)"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={streaming !== null}
            rows={2}
          />
          <div className="composer__footer">
            <span className={`composer__hint tabular ${overCharLimit ? 'composer__hint--warn' : ''}`}>
              {draft.length.toLocaleString()} / {MAX_MESSAGE_CHARS.toLocaleString()} chars
              {overCharLimit ? ' (exceeds input guardrail limit)' : ''}
            </span>
            <button
              type="submit"
              className="btn btn--primary btn--sm"
              disabled={streaming !== null || !draft.trim() || overCharLimit}
            >
              <SendIcon size={15} />
              <span>{streaming !== null ? 'Streaming…' : 'Send'}</span>
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
