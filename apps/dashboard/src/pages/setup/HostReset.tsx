import { useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../../api/client'
import { PasswordFields, passwordErrors } from '../../components/people/PasswordFields'
import { Button, ErrorText, Label, Modal, Select } from '../../components/ui'

interface SignIn {
  user_id: number
  username: string
  name: string
}

// In the desktop app only: a new password for anyone in the household, set on the computer that
// runs Njord, for when nobody can sign in to do it from Settings. The backend accepts it only from
// this app's own window.
export function HostReset({ onClose }: { onClose: () => void }) {
  const [signIns, setSignIns] = useState<SignIn[] | null>(null)
  const [who, setWho] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<{ password?: string; confirm?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api
      .get<SignIn[]>('/host/sign-ins')
      .then((rows) => {
        setSignIns(rows)
        setWho(rows[0] ? String(rows[0].user_id) : '')
      })
      .catch((e) => setError(errorText(e)))
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    const found = passwordErrors(password, confirm)
    setErrors(found)
    if (found.password || found.confirm || !who) return
    setBusy(true)
    setError(null)
    try {
      await api.put(`/host/sign-ins/${who}/password`, { password })
      const name = signIns?.find((s) => String(s.user_id) === who)?.name ?? 'They'
      setDone(`${name} can sign in with the new password now.`)
      setPassword('')
      setConfirm('')
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Set a new password" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-muted">For someone who has lost theirs. Only this computer can do this: every session of theirs ends.</p>
        <Label text="Whose password">
          <Select value={who} onChange={(e) => setWho(e.target.value)} disabled={!signIns}>
            {(signIns ?? []).map((s) => (
              <option key={s.user_id} value={s.user_id}>
                {s.name} ({s.username})
              </option>
            ))}
          </Select>
        </Label>
        <PasswordFields password={password} confirm={confirm} onPassword={setPassword} onConfirm={setConfirm} label="New password" confirmLabel="Type the new password again" errors={errors} />
        {error && <ErrorText>{error}</ErrorText>}
        {done && (
          <p role="status" className="text-sm font-semibold text-ok">
            {done}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={busy || !signIns}>
            Set the new password
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Close
          </Button>
        </div>
      </form>
    </Modal>
  )
}
