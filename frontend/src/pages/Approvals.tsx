import { useCallback, useEffect, useState } from 'react'
import { api, type Approval } from '../api'

export default function Approvals() {
  const [items, setItems] = useState<Approval[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => api.listApprovals().then(setItems), [])

  useEffect(() => {
    load().catch((e: Error) => setError(e.message))
  }, [load])

  async function decide(id: string, approve: boolean) {
    setError(null)
    try {
      await api.decide(id, approve)
    } catch (e) {
      setError((e as Error).message)
    }
    await load().catch(() => undefined)
  }

  return (
    <section>
      <h1>Pending approvals</h1>
      {error && <p role="alert">{error}</p>}
      {items?.length === 0 && <p>Nothing pending.</p>}
      <ul>
        {items?.map((a) => (
          <li key={a.id}>
            <strong>{a.action}</strong> order {String(a.args.order_id)} (expires{' '}
            {new Date(a.expires_at).toLocaleString()})
            <button onClick={() => decide(a.id, true)}>Approve</button>
            <button onClick={() => decide(a.id, false)}>Reject</button>
          </li>
        ))}
      </ul>
    </section>
  )
}
