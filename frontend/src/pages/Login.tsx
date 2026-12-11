import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { ApiError, type Role } from '../api'
import { useAuth } from '../authContext'
import { AlertIcon, BrandLogo, ChevronDownIcon } from '../components/Icons'

const DEV_PRESETS: Array<{ subject: string; role: Role; label: string; hint: string }> = [
  { subject: 'cust_alice', role: 'customer', label: 'Alice (Customer)', hint: 'ORD-1001, 1002, 1003' },
  { subject: 'cust_bob', role: 'customer', label: 'Bob (Customer)', hint: 'ORD-2001 (shipped)' },
  { subject: 'agent_1', role: 'agent', label: 'Support Agent', hint: 'Approvals & transcripts' },
  { subject: 'admin_1', role: 'admin', label: 'Admin', hint: 'Approvals & knowledge base' },
]

export default function Login() {
  const { me, login, register, devLogin } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState<'signin' | 'register'>('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [devOpen, setDevOpen] = useState(false)
  const [devSubject, setDevSubject] = useState('cust_alice')
  const [devRole, setDevRole] = useState<Role>('customer')

  if (me) return <Navigate to="/" replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      if (mode === 'register') await register(email, password)
      else await login(email, password)
      navigate('/')
    } catch (err) {
      if (err instanceof ApiError) {
        if (mode === 'register' && err.status === 403) {
          setError('Self-registration is currently disabled on this server. Ask an admin for an account.')
        } else {
          setError(err.message)
        }
      } else {
        setError('Could not reach the server')
      }
    } finally {
      setBusy(false)
    }
  }

  async function runDevLogin(subject: string, role: Role) {
    setError(null)
    setBusy(true)
    try {
      await devLogin(subject, role)
      navigate('/')
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError('Dev token minting is disabled (APP_ENV is not dev).')
      } else {
        setError(err instanceof ApiError ? err.message : 'Could not reach the server')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="auth-card" aria-label="Authentication">
      <div className="auth-card__brand">
        <BrandLogo size={32} />
        <div>
          <h1 className="auth-card__title">Serviq</h1>
          <p className="auth-card__subtitle">AI Customer Support &amp; Human Approvals</p>
        </div>
      </div>

      <div className="auth-tabs" role="tablist" aria-label="Authentication mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'signin'}
          className={`auth-tab ${mode === 'signin' ? 'auth-tab--active' : ''}`}
          onClick={() => {
            setMode('signin')
            setError(null)
          }}
        >
          Sign in
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          className={`auth-tab ${mode === 'register' ? 'auth-tab--active' : ''}`}
          onClick={() => {
            setMode('register')
            setError(null)
          }}
        >
          Create account
        </button>
      </div>

      <form onSubmit={submit} className="auth-form">
        <label className="field">
          <span className="field__label">Email</span>
          <input
            className="input"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </label>

        <label className="field">
          <span className="field__label">Password</span>
          <input
            className="input"
            type="password"
            autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={mode === 'register' ? 10 : 1}
            required
          />
          {mode === 'register' && (
            <span className="field__hint">Must be at least 10 characters. Creates a customer account.</span>
          )}
        </label>

        {error && (
          <div className="alert alert--danger" role="alert">
            <AlertIcon size={17} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{error}</span>
          </div>
        )}

        <button type="submit" className="btn btn--primary" disabled={busy}>
          {busy ? 'Signing in…' : mode === 'register' ? 'Create customer account' : 'Sign in'}
        </button>
      </form>

      <div className="dev-box">
        <button
          type="button"
          className="dev-box__toggle"
          aria-expanded={devOpen}
          onClick={() => setDevOpen((o) => !o)}
        >
          <span>Developer quick sign-in (APP_ENV=dev)</span>
          <ChevronDownIcon
            size={16}
            style={{ transform: devOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s ease' }}
          />
        </button>

        {devOpen && (
          <>
            <div className="dev-presets">
              {DEV_PRESETS.map((preset) => (
                <button
                  key={preset.subject}
                  type="button"
                  className="dev-preset"
                  disabled={busy}
                  onClick={() => runDevLogin(preset.subject, preset.role)}
                >
                  <span className="dev-preset__name">{preset.label}</span>
                  <span className="dev-preset__desc">{preset.hint}</span>
                </button>
              ))}
            </div>

            <form
              className="auth-form"
              onSubmit={(e) => {
                e.preventDefault()
                if (devSubject.trim()) void runDevLogin(devSubject.trim(), devRole)
              }}
            >
              <div style={{ display: 'grid', gridTemplateColumns: '1fr auto auto', gap: '0.45rem' }}>
                <input
                  className="input"
                  aria-label="Dev subject"
                  placeholder="subject (e.g. cust_alice)"
                  value={devSubject}
                  onChange={(e) => setDevSubject(e.target.value)}
                />
                <select
                  className="select"
                  aria-label="Dev role"
                  value={devRole}
                  onChange={(e) => setDevRole(e.target.value as Role)}
                >
                  <option value="customer">customer</option>
                  <option value="agent">agent</option>
                  <option value="admin">admin</option>
                </select>
                <button type="submit" className="btn btn--secondary btn--sm" disabled={busy}>
                  Mint token
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </section>
  )
}
