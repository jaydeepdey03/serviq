import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, setUnauthorizedHandler, tokenStore, type Me, type Role } from './api'
import { AuthContext } from './authContext'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(() => tokenStore.get() !== null)

  const logout = useCallback(() => {
    tokenStore.clear()
    setMe(null)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(logout)
    return () => setUnauthorizedHandler(null)
  }, [logout])

  useEffect(() => {
    if (!tokenStore.get()) return
    let active = true
    api
      .me()
      .then((user) => {
        if (active) setMe(user)
      })
      .catch(() => {
        tokenStore.clear()
        if (active) setMe(null)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const { access_token } = await api.login(email, password)
    tokenStore.set(access_token)
    setMe(await api.me())
  }, [])

  const register = useCallback(async (email: string, password: string) => {
    const { access_token } = await api.register(email, password)
    tokenStore.set(access_token)
    setMe(await api.me())
  }, [])

  const devLogin = useCallback(async (subject: string, role: Role) => {
    const { access_token } = await api.devToken(subject, role)
    tokenStore.set(access_token)
    setMe(await api.me())
  }, [])

  const value = useMemo(
    () => ({ me, loading, register, login, devLogin, logout }),
    [me, loading, register, login, devLogin, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
