import { useState, type FormEvent } from 'react'
import { api, ApiError, errorText } from '../../api/client'
import { useAuth } from '../../auth'
import { PasswordFields, passwordErrors } from '../../components/people/PasswordFields'
import { Button, Card, ErrorText, Input, PersonMark } from '../../components/ui'
import { isDemo } from '../../demo/mode'
import { useHousehold } from '../../lib/household'

// Sign-in and security: who you are on this browser, and your own password (with the current one).
export function SignInSecurity() {
  const { state, signOut } = useAuth()
  const { members } = useHousehold()
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<{ current?: string; password?: string; confirm?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  if (state.status !== 'authed') return null
  const user = state.user

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setDone(false)
    const found = {
      ...passwordErrors(password, confirm),
      current: current ? undefined : 'Type your current password',
    }
    if (!found.password && password === current) found.password = 'Choose a password different from the current one'
    setErrors(found)
    if (found.current || found.password || found.confirm) return
    try {
      await api.put('/auth/password', { current, new: password })
      setCurrent('')
      setPassword('')
      setConfirm('')
      setDone(true)
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setErrors({ current: 'That is not your current password' })
      else setError(errorText(e))
    }
  }

  return (
    <div className="space-y-4">
      <Card title="You">
        <div className="flex flex-wrap items-center gap-3">
          <PersonMark people={members} id={user.member_id} name={user.member_name} size="md" />
          <div className="mr-auto">
            <p className="text-sm font-semibold text-ink">{user.member_name}</p>
            <p className="text-small text-muted">Signed in as {user.username} on this browser</p>
          </div>
          {!isDemo() && (
            <Button variant="ghost" onClick={() => void signOut()}>
              Sign out
            </Button>
          )}
        </div>
        <p className="mt-3 text-small text-muted">A session ends when you sign out or after a fixed number of hours.</p>
      </Card>
      <Card title="Change your password">
        <form onSubmit={submit} noValidate aria-label="Change your password" className="max-w-md space-y-4">
          <div>
            <label htmlFor="current-password" className="block text-sm font-semibold text-ink">
              Current password
            </label>
            <Input
              id="current-password"
              type="password"
              autoComplete="current-password"
              maxLength={500}
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              aria-invalid={errors.current ? true : undefined}
              aria-describedby={errors.current ? 'current-password-error' : undefined}
              className="mt-1.5 w-full"
            />
            {errors.current && (
              <p id="current-password-error" className="mt-1 text-small text-danger">
                {errors.current}
              </p>
            )}
          </div>
          <PasswordFields
            password={password}
            confirm={confirm}
            onPassword={setPassword}
            onConfirm={setConfirm}
            label="New password"
            confirmLabel="Type the new password again"
            hint="12 or more characters, different from the current one."
            errors={errors}
          />
          <p className="text-small text-muted">
            Njord cannot recover a forgotten password. If you lose this one, anyone else in the household with a sign-in can set a new one for you in Household and people, or it can be reset from the command line on the server.
          </p>
          {error && <ErrorText>{error}</ErrorText>}
          {done && (
            <p role="status" className="text-small font-semibold text-ok">
              Password changed. Other browsers signed in as you have been signed out.
            </p>
          )}
          <Button type="submit">Change password</Button>
        </form>
      </Card>
    </div>
  )
}
