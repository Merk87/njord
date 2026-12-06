import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { isHost } from '../../lib/host'
import type { User } from '../../types'
import Login from '../Login'
import { HostReset } from './HostReset'
import Setup from './Setup'

// Nobody signed in: a new install goes through setup, everyone else signs in.
export default function SignedOut({ onSignedIn }: { onSignedIn: (user: User, next?: string) => void }) {
  const [screen, setScreen] = useState<'checking' | 'setup' | 'sign-in'>('checking')
  const [resetting, setResetting] = useState(false)
  useEffect(() => {
    api
      .get<{ needed: boolean }>('/setup')
      .then((s) => setScreen(s.needed ? 'setup' : 'sign-in'))
      .catch(() => setScreen('sign-in'))
  }, [])
  if (screen === 'checking') return <p className="grid min-h-screen place-items-center bg-page text-muted">Loading…</p>
  if (screen === 'setup') return <Setup onDone={onSignedIn} onSignIn={() => setScreen('sign-in')} />
  if (!isHost()) return <Login onLoggedIn={onSignedIn} />
  return (
    <>
      <Login onLoggedIn={onSignedIn} />
      <p className="fixed inset-x-0 bottom-6 text-center">
        <button type="button" onClick={() => setResetting(true)} className="text-sm font-semibold text-ink underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-accent">
          Forgotten a password? Set a new one on this computer
        </button>
      </p>
      {resetting && <HostReset onClose={() => setResetting(false)} />}
    </>
  )
}
