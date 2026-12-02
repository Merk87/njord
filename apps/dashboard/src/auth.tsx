import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, setCsrfToken, setUnauthorizedHandler } from './api/client'
import { forgetCloseDrafts } from './pages/inbox/store'
import type { SessionInfo, User } from './types'

type State = { status: 'loading' } | { status: 'anon' } | { status: 'authed'; user: User }
interface AuthValue {
  state: State
  signedIn: (user: User) => void
  signOut: () => Promise<void>
}
const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: 'loading' })
  useEffect(() => {
    setUnauthorizedHandler(() => setState({ status: 'anon' }))
    api
      .get<SessionInfo>('/auth/me')
      .then((s) => {
        setCsrfToken(s.csrf_token)
        setState({ status: 'authed', user: s.user })
      })
      .catch(() => setState({ status: 'anon' }))
    return () => setUnauthorizedHandler(null)
  }, [])
  const signedIn = useCallback((user: User) => setState({ status: 'authed', user }), [])
  const signOut = useCallback(async () => {
    await api.post('/auth/logout').catch(() => undefined)
    setCsrfToken(null)
    forgetCloseDrafts()
    setState({ status: 'anon' })
  }, [])
  const value = useMemo(() => ({ state, signedIn, signOut }), [state, signedIn, signOut])
  return <AuthContext value={value}>{children}</AuthContext>
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
