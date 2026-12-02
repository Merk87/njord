import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { User } from '../../types'
import Login from '../Login'
import Setup from './Setup'

// Nobody signed in: a new install goes through setup, everyone else signs in.
export default function SignedOut({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [screen, setScreen] = useState<'checking' | 'setup' | 'sign-in'>('checking')
  useEffect(() => {
    api
      .get<{ needed: boolean }>('/setup')
      .then((s) => setScreen(s.needed ? 'setup' : 'sign-in'))
      .catch(() => setScreen('sign-in'))
  }, [])
  if (screen === 'checking') return <p className="grid min-h-screen place-items-center bg-page text-muted">Loading…</p>
  if (screen === 'setup') return <Setup onDone={onSignedIn} onSignIn={() => setScreen('sign-in')} />
  return <Login onLoggedIn={onSignedIn} />
}
