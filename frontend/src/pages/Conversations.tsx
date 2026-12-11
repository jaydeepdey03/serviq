import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type ConversationSummary } from '../api'
import { useAuth } from '../authContext'

export default function Conversations() {
  const { me } = useAuth()
  const navigate = useNavigate()
  const [items, setItems] = useState<ConversationSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .listConversations()
      .then(setItems)
      .catch((e: Error) => setError(e.message))
  }, [])

  async function create() {
    const { id } = await api.createConversation()
    navigate(`/c/${id}`)
  }

  return (
    <section>
      <h1>Conversations</h1>
      {me?.role === 'customer' && <button onClick={create}>New conversation</button>}
      {error && <p role="alert">{error}</p>}
      {items?.length === 0 && <p>No conversations yet.</p>}
      <ul>
        {items?.map((c) => (
          <li key={c.id}>
            <Link to={`/c/${c.id}`}>{new Date(c.created_at).toLocaleString()}</Link> — {c.status}
            {me?.role !== 'customer' && <> ({c.customer_id})</>}
          </li>
        ))}
      </ul>
    </section>
  )
}
