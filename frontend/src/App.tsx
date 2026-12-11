import { useEffect, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import { useAuth } from './authContext'
import { RoleBadge } from './components/Badges'
import { BrandLogo, ChatIcon, CheckShieldIcon, DocIcon, LogoutIcon } from './components/Icons'
import { RequireAuth } from './RequireAuth'
import Approvals from './pages/Approvals'
import Chat from './pages/Chat'
import Conversations from './pages/Conversations'
import Documents from './pages/Documents'
import Login from './pages/Login'

function ShellLayout({ children }: { children: React.ReactNode }) {
  const { me, logout } = useAuth()
  const location = useLocation()
  const [healthy, setHealthy] = useState<boolean | null>(null)
  const [pendingApprovals, setPendingApprovals] = useState<number | null>(null)

  useEffect(() => {
    let active = true
    api
      .healthz()
      .then((res) => {
        if (active) setHealthy(res.status === 'ok')
      })
      .catch(() => {
        if (active) setHealthy(false)
      })
    return () => {
      active = false
    }
  }, [location.pathname])

  useEffect(() => {
    if (!me || me.role === 'customer') return
    let active = true
    api
      .listApprovals()
      .then((items) => {
        if (active) setPendingApprovals(items.length)
      })
      .catch(() => {
        if (active) setPendingApprovals(null)
      })
    return () => {
      active = false
    }
  }, [me, location.pathname])

  if (!me) {
    return <main className="auth-layout">{children}</main>
  }

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary navigation">
        <Link to="/" className="brand">
          <BrandLogo size={26} />
          <div className="brand__text">
            <span className="brand__name">Serviq</span>
            <span className="brand__sub">Support Desk</span>
          </div>
        </Link>

        <nav className="nav-links">
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              `nav-link ${isActive || location.pathname.startsWith('/c/') ? 'nav-link--active' : ''}`
            }
          >
            <ChatIcon size={17} />
            <span>Conversations</span>
          </NavLink>

          {me.role !== 'customer' && (
            <NavLink
              to="/approvals"
              className={({ isActive }) => `nav-link ${isActive ? 'nav-link--active' : ''}`}
            >
              <CheckShieldIcon size={17} />
              <span>Approvals</span>
              {pendingApprovals !== null && pendingApprovals > 0 && (
                <span className="nav-count" aria-label={`${pendingApprovals} pending`}>
                  {pendingApprovals}
                </span>
              )}
            </NavLink>
          )}

          {me.role === 'admin' && (
            <NavLink
              to="/documents"
              className={({ isActive }) => `nav-link ${isActive ? 'nav-link--active' : ''}`}
            >
              <DocIcon size={17} />
              <span>Knowledge Base</span>
            </NavLink>
          )}
        </nav>

        <div className="sidebar__footer">
          <div className="health-pill" title="Backend /healthz status">
            <span
              className={`health-dot ${
                healthy === true ? 'health-dot--ok' : healthy === false ? 'health-dot--err' : ''
              }`}
            />
            <span>
              {healthy === true ? 'API connected' : healthy === false ? 'API unreachable' : 'Checking API…'}
            </span>
          </div>

          <div className="user-card">
            <div className="user-card__meta">
              <span className="user-card__subject" title={me.subject}>
                {me.subject}
              </span>
              <RoleBadge role={me.role} />
            </div>
            <button type="button" className="btn btn--ghost btn--icon" onClick={logout} title="Sign out">
              <LogoutIcon size={16} />
              <span className="sr-only">Sign out</span>
            </button>
          </div>
        </div>
      </aside>

      <div className="main-column">
        <header className="mobile-bar">
          <Link to="/" className="brand">
            <BrandLogo size={22} />
            <span className="brand__name">Serviq</span>
          </Link>
          <div className="mobile-bar__actions">
            <RoleBadge role={me.role} />
            <button type="button" className="btn btn--ghost btn--sm" onClick={logout}>
              Sign out
            </button>
          </div>
        </header>

        <nav className="mobile-tabs" aria-label="Mobile navigation">
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              `mobile-tab ${isActive || location.pathname.startsWith('/c/') ? 'mobile-tab--active' : ''}`
            }
          >
            Conversations
          </NavLink>
          {me.role !== 'customer' && (
            <NavLink
              to="/approvals"
              className={({ isActive }) => `mobile-tab ${isActive ? 'mobile-tab--active' : ''}`}
            >
              Approvals {pendingApprovals ? `(${pendingApprovals})` : ''}
            </NavLink>
          )}
          {me.role === 'admin' && (
            <NavLink
              to="/documents"
              className={({ isActive }) => `mobile-tab ${isActive ? 'mobile-tab--active' : ''}`}
            >
              Knowledge Base
            </NavLink>
          )}
        </nav>

        <main className="page-container">{children}</main>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <ShellLayout>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth />}>
          <Route path="/" element={<Conversations />} />
          <Route path="/c/:id" element={<Chat />} />
        </Route>
        <Route element={<RequireAuth roles={['agent', 'admin']} />}>
          <Route path="/approvals" element={<Approvals />} />
        </Route>
        <Route element={<RequireAuth roles={['admin']} />}>
          <Route path="/documents" element={<Documents />} />
        </Route>
      </Routes>
    </ShellLayout>
  )
}
