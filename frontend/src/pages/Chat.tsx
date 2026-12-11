import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useParams } from 'react-router-dom'
import { api, type ChatMessage, type Conversation } from '../api'
import { useAuth } from '../authContext'

export default function Chat() {
  const { id = '' } = useParams()
  const { me } = useAuth()
  const [convo, setConvo] = useState<Conversation | null>(null)
  const [draft, setDraft] = useState('')
  const [streaming, setStreaming] = useState<string | null>(null)
  const [notes, setNotes] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(() => api.getConversation(id).then(setConvo), [id])

  useEffect(() => {
    reload().catch((e: Error) => setError(e.message))
  }, [reload])

  const closed = convo?.status === 'closed'
  const isOwner = me?.role === 'customer'

  async function send(e: FormEvent) {
    e.preventDefault()
    const content = draft.trim()
    if (!content) return
    setDraft('')
    setError(null)
    setNotes([])
    setStreaming('')
    setConvo((c) => c && { ...c, messages: [...c.messages, { role: 'user', content, intent: null }] })
    try {
      for await (const ev of api.sendMessage(id, content)) {
        const data = ev.data as Record<string, unknown>
        if (ev.event === 'token') setStreaming((s) => (s ?? '') + String(data.text))
        else if (ev.event === 'approval_required') setNotes((n) => [...n, 'Sent to a human for approval.'])
        else if (ev.event === 'guardrail') setNotes((n) => [...n, 'Message blocked by safety checks.'])
        else if (ev.event === 'error') setError(String(data.message))
      }
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setStreaming(null)
      await reload().catch(() => undefined)
    }
  }

  async function close() {
    await api.closeConversation(id)
    await reload()
  }

  const rows: ChatMessage[] = convo?.messages ?? []
  return (
    <section>
      <h1>Conversation {closed && '(closed)'}</h1>
      <ul className="messages">
        {rows.map((m, i) => (
          <li key={i} className={m.role}>
            <strong>{m.role}:</strong> {m.content}
          </li>
        ))}
        {streaming !== null && (
          <li className="assistant">
            <strong>assistant:</strong> {streaming}
          </li>
        )}
      </ul>
      {notes.map((n) => (
        <p key={n} className="note">
          {n}
        </p>
      ))}
      {error && <p role="alert">{error}</p>}
      {isOwner && !closed && (
        <form onSubmit={send}>
          <input
            aria-label="Message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={streaming !== null}
          />
          <button type="submit" disabled={streaming !== null}>
            Send
          </button>
          <button type="button" onClick={close}>
            Close conversation
          </button>
        </form>
      )}
    </section>
  )
}
