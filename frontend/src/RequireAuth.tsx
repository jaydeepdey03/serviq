import { Navigate, Outlet } from 'react-router-dom'
import type { Role } from './api'
import { useAuth } from './authContext'

export function RequireAuth({ roles }: { roles?: Role[] }) {
  const { me, loading } = useAuth()
  if (loading) {
    return (
      <div className="center-state">
        <div className="spinner" aria-hidden="true" />
        <p>Verifying session…</p>
      </div>
    )
  }
  if (!me) return <Navigate to="/login" replace />
  if (roles && !roles.includes(me.role)) return <Navigate to="/" replace />
  return <Outlet />
}
