import { Navigate, Outlet } from 'react-router-dom'
import type { Me } from './api'
import { useAuth } from './authContext'

export function RequireAuth({ roles }: { roles?: Me['role'][] }) {
  const { me, loading } = useAuth()
  if (loading) return <p>Loading…</p>
  if (!me) return <Navigate to="/login" replace />
  if (roles && !roles.includes(me.role)) return <Navigate to="/" replace />
  return <Outlet />
}
