import { useState, type FormEvent } from 'react'
import { api, ApiError, setCsrfToken } from '../api/client'
import { Button, ErrorText, Input, Label, Logo } from '../components/ui'
import type { SessionInfo, User } from '../types'

export default function Login({ onLoggedIn }: { onLoggedIn: (user: User) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (pending) return
    setPending(true)
    setError(null)
    try {
      const session = await api.post<SessionInfo>('/auth/login', { username, password })
      setCsrfToken(session.csrf_token)
      onLoggedIn(session.user)
    } catch (e) {
      // A refused sign-in says what happened in plain words; anything else keeps the server's reason.
      setError(e instanceof ApiError ? (e.status === 401 ? 'That username and password do not match.' : e.message) : 'Could not reach the server')
      setPassword('')
    } finally {
      setPending(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-page p-4">
      <form onSubmit={submit} aria-labelledby="sign-in-title" className="w-full max-w-sm space-y-4 rounded-tile bg-surface p-6 shadow-tile medium:p-8">
        <div>
          <Logo variant="lockup" className="h-9" />
          <h1 id="sign-in-title" className="sr-only">Sign in to Njord</h1>
          <p className="mt-2 text-sm text-muted">Private household finance</p>
        </div>
        <Label text="Username">
          <Input name="username" maxLength={100} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
        </Label>
        <Label text="Password">
          <Input name="password" type="password" maxLength={500} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        </Label>
        {error && <ErrorText>{error}</ErrorText>}
        <Button type="submit" disabled={pending} className="w-full">
          {pending ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </main>
  )
}
