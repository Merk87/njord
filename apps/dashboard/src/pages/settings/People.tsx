import clsx from 'clsx'
import { useState, type FormEvent, type ReactNode } from 'react'
import { api, errorText } from '../../api/client'
import { useAuth } from '../../auth'
import { PasswordFields, passwordErrors, USERNAME, usernameFrom } from '../../components/people/PasswordFields'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Button, Card, ErrorText, Input, Label, PersonMark, SkeletonRows, initial, memberBg } from '../../components/ui'
import { useHousehold } from '../../lib/household'
import { useApi } from '../../lib/useApi'
import type { Person } from '../../types'

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// Household and people: everyone, with whether they can sign in. Edit opens one person in place
// (rename, sign-in, remove); Add a person opens a name field. Everyone signed in is equal.
export function HouseholdPeople() {
  const { members, reloadMembers } = useHousehold()
  const { state } = useAuth()
  const me = state.status === 'authed' ? state.user.member_id : null
  const res = useApi<Person[]>('/people')
  const [open, setOpen] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const people = Array.isArray(res.data) ? res.data : null
  const changed = () => {
    res.reload()
    reloadMembers()
  }
  const signIns = people?.filter((p) => p.sign_in).length ?? 0
  return (
    <Card title="Household and people" subtitle={people && `${plural(people.length, 'person', 'people')}, ${signIns} with a sign-in`}>
      {!people ? (
        <SkeletonRows rows={3} />
      ) : (
        <ul className="divide-y divide-line">
          {people.map((p) => (
            <li key={p.id} className="py-3">
              <div className="flex items-center gap-3">
                <PersonMark people={members.length ? members : people} id={p.id} name={p.name} size="md" />
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 text-sm font-semibold text-ink">
                    {p.name}
                    {p.id === me && <Badge>You</Badge>}
                  </p>
                  <p className="text-small text-muted">{summaryOf(p)}</p>
                </div>
                <Button variant="ghost" aria-expanded={open === p.id} aria-label={`${open === p.id ? 'Close' : 'Edit'} ${p.name}`} onClick={() => setOpen(open === p.id ? null : p.id)}>
                  {open === p.id ? 'Close' : 'Edit'}
                </Button>
              </div>
              {open === p.id && <PersonPanel person={p} isMe={p.id === me} onChanged={changed} onRemoved={() => setOpen(null)} />}
            </li>
          ))}
        </ul>
      )}
      {people && (adding ? <AddPerson position={people.length} onDone={() => setAdding(false)} onAdded={changed} /> : (
        <Button variant="ghost" className="mt-3" onClick={() => setAdding(true)}>
          + Add a person
        </Button>
      ))}
      <p className="mt-3 text-small text-muted">Each person has a colour and an initial everywhere their money appears, by their place in this list.</p>
    </Card>
  )
}

function summaryOf(p: Person) {
  const access = p.sign_in ? `Signs in as ${p.sign_in.username}` : 'No sign-in'
  const owns = p.accounts > 0 ? `owns or shares ${plural(p.accounts, 'account')}` : p.flows > 0 ? 'has scheduled money' : 'owns nothing yet'
  return `${access} · ${owns}`
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t border-line py-4 first:border-t-0 first:pt-0 last:pb-0">
      <h4 className="text-sm font-semibold text-ink">{title}</h4>
      <div className="mt-2">{children}</div>
    </div>
  )
}

function PersonPanel({ person, isMe, onChanged, onRemoved }: { person: Person; isMe: boolean; onChanged: () => void; onRemoved: () => void }) {
  const [name, setName] = useState(person.name)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [form, setForm] = useState<'sign-in' | 'password' | 'remove' | 'remove-sign-in' | null>(null)

  async function run(action: () => Promise<unknown>, done: string, after?: () => void) {
    setError(null)
    setNote(null)
    try {
      await action()
      setNote(done)
      setForm(null)
      after?.()
      onChanged()
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <div className="mt-3 rounded-tile-compact bg-surface-2 p-4 medium:ml-12">
      <Section title="Name">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            void run(() => api.put(`/members/${person.id}`, { name }), 'Name saved.')
          }}
        >
          <Input aria-label={`Name of ${person.name}`} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} className="w-64 max-w-full" />
          <Button type="submit" variant="ghost" disabled={!name.trim() || name.trim() === person.name}>
            Save name
          </Button>
        </form>
        <p className="mt-1 text-small text-muted">Their colour stays: it follows their place in the list, not their name.</p>
      </Section>

      <Section title="Sign-in">
        {isMe ? (
          <p className="text-small text-muted">
            This is you. Change your password in{' '}
            <RouterLink href="/settings/security" className="font-semibold text-ink underline underline-offset-2">
              Sign-in and security
            </RouterLink>
            .
          </p>
        ) : person.sign_in ? (
          form === 'password' ? (
            <NewPasswordForm
              name={person.name}
              onCancel={() => setForm(null)}
              onSubmit={(password) => run(() => api.put(`/users/${person.sign_in!.id}/password`, { new: password }), `${person.name} has a new password. Any browser they were signed in on is signed out.`)}
            />
          ) : form === 'remove-sign-in' ? (
            <Confirm
              question={`Remove ${person.name}’s sign-in?`}
              detail="They are signed out everywhere and can no longer sign in. Their money stays."
              yes={`Remove ${person.name}’s sign-in`}
              no="Keep it"
              onYes={() => run(() => api.delete(`/users/${person.sign_in!.id}`), `${person.name} can no longer sign in.`)}
              onNo={() => setForm(null)}
            />
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <p className="mr-auto text-small text-muted">Signs in as {person.sign_in.username}.</p>
              <Button variant="ghost" onClick={() => setForm('password')}>
                Give {person.name} a new password
              </Button>
              <Button variant="danger" onClick={() => setForm('remove-sign-in')}>
                Remove sign-in
              </Button>
            </div>
          )
        ) : form === 'sign-in' ? (
          <SignInForm person={person} onCancel={() => setForm(null)} onSubmit={(username, password) => run(() => api.post('/users', { member_id: person.id, username, password }), `${person.name} can now sign in as ${username}.`)} />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <p className="mr-auto text-small text-muted">{person.name} has no sign-in yet. Their money still shows for everyone else.</p>
            <Button variant="ghost" onClick={() => setForm('sign-in')}>
              Give {person.name} a sign-in
            </Button>
          </div>
        )}
      </Section>

      <Section title="Remove">
        {person.accounts > 0 ? (
          <p className="text-small text-muted">
            {person.name} owns or shares {plural(person.accounts, 'account')}, so they cannot be removed. Move those accounts to someone else first, in{' '}
            <RouterLink href="/accounts" className="font-semibold text-ink underline underline-offset-2">
              Accounts
            </RouterLink>
            .
          </p>
        ) : person.flows > 0 ? (
          <p className="text-small text-muted">
            {person.name} has scheduled money, so they cannot be removed. Change it in{' '}
            <RouterLink href="/plan?tab=scheduled" className="font-semibold text-ink underline underline-offset-2">
              Plan
            </RouterLink>{' '}
            first.
          </p>
        ) : person.sign_in ? (
          <p className="text-small text-muted">{isMe ? 'You can sign in, so you cannot remove yourself.' : `${person.name} can sign in, so remove their sign-in first.`}</p>
        ) : form === 'remove' ? (
          <Confirm
            question={`Remove ${person.name}?`}
            detail="They own nothing, so no money changes. People after them in the list move up one colour."
            yes={`Remove ${person.name}`}
            no={`Keep ${person.name}`}
            onYes={() => run(() => api.delete(`/members/${person.id}`), `${person.name} was removed.`, onRemoved)}
            onNo={() => setForm(null)}
          />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <p className="mr-auto text-small text-muted">{person.name} owns nothing, so removing them changes no totals.</p>
            <Button variant="danger" onClick={() => setForm('remove')}>
              Remove {person.name}
            </Button>
          </div>
        )}
      </Section>
      {error && <ErrorText>{error}</ErrorText>}
      {note && (
        <p role="status" className="mt-2 text-small font-semibold text-ok">
          {note}
        </p>
      )}
    </div>
  )
}

function Confirm({ question, detail, yes, no, onYes, onNo }: { question: string; detail: string; yes: string; no: string; onYes: () => void; onNo: () => void }) {
  return (
    <div role="group" aria-label={question}>
      <p className="text-sm font-semibold text-danger">{question}</p>
      <p className="mt-1 text-small text-muted">{detail}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="danger" onClick={onYes}>
          {yes}
        </Button>
        <Button variant="ghost" onClick={onNo}>
          {no}
        </Button>
      </div>
    </div>
  )
}

function SignInForm({ person, onCancel, onSubmit }: { person: Person; onCancel: () => void; onSubmit: (username: string, password: string) => Promise<void> }) {
  const [username, setUsername] = useState(usernameFrom(person.name))
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<{ username?: string; password?: string; confirm?: string }>({})
  function submit(event: FormEvent) {
    event.preventDefault()
    const found = { ...passwordErrors(password, confirm), username: USERNAME.test(username) ? undefined : 'The username needs 3 to 100 lowercase letters, digits, dots, dashes or underscores' }
    setErrors(found)
    if (!found.username && !found.password && !found.confirm) void onSubmit(username, password)
  }
  return (
    <form onSubmit={submit} noValidate aria-label={`Give ${person.name} a sign-in`} className="space-y-4">
      <Label text="Username">
        <Input value={username} maxLength={100} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(e) => setUsername(e.target.value.toLowerCase().replace(/\s+/g, ''))} aria-invalid={errors.username ? true : undefined} className="w-64 max-w-full" />
      </Label>
      {errors.username && <ErrorText>{errors.username}</ErrorText>}
      <PasswordFields
        password={password}
        confirm={confirm}
        onPassword={setPassword}
        onConfirm={setConfirm}
        label={`Password for ${person.name}`}
        confirmLabel="Type it again"
        hint={`12 or more characters. Tell ${person.name} in person; they can change it once signed in.`}
        errors={errors}
      />
      <p className="text-small text-muted">Njord cannot recover passwords. If {person.name} loses it, give them a new one here.</p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit">Create {person.name}’s sign-in</Button>
      </div>
    </form>
  )
}

function NewPasswordForm({ name, onCancel, onSubmit }: { name: string; onCancel: () => void; onSubmit: (password: string) => Promise<void> }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<{ password?: string; confirm?: string }>({})
  function submit(event: FormEvent) {
    event.preventDefault()
    const found = passwordErrors(password, confirm)
    setErrors(found)
    if (!found.password && !found.confirm) void onSubmit(password)
  }
  return (
    <form onSubmit={submit} noValidate aria-label={`Give ${name} a new password`} className="space-y-4">
      <PasswordFields password={password} confirm={confirm} onPassword={setPassword} onConfirm={setConfirm} label={`New password for ${name}`} confirmLabel="Type it again" hint={`12 or more characters. Tell ${name} in person.`} errors={errors} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit">Set {name}’s new password</Button>
      </div>
    </form>
  )
}

// Inline: the name, the colour and initial they will get, then Add.
function AddPerson({ position, onDone, onAdded }: { position: number; onDone: () => void; onAdded: () => void }) {
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError('Type their name first.')
    try {
      await api.post('/members', { name })
      onAdded()
      onDone()
    } catch (e) {
      setError(errorText(e))
    }
  }
  return (
    <form onSubmit={submit} noValidate aria-label="Add a person" className="mt-3 rounded-tile-compact bg-surface-2 p-4">
      <div className="flex flex-wrap items-end gap-2">
        <span aria-hidden="true" className={clsx('mb-0.5 inline-grid size-9 shrink-0 place-items-center rounded-control text-sm font-bold text-page', memberBg(position))}>
          {initial(name || '?')}
        </span>
        <Label text="New person’s name">
          <Input value={name} maxLength={60} autoFocus onChange={(e) => setName(e.target.value)} className="w-64 max-w-full" />
        </Label>
        <Button type="submit">Add</Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
      <p className="mt-2 text-small text-muted">{name.trim() ? `${name.trim()} will be colour ${position + 1}.` : `They will be colour ${position + 1}.`} You can give them a sign-in after adding them.</p>
      {error && <ErrorText>{error}</ErrorText>}
    </form>
  )
}
