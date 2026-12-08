import clsx from 'clsx'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { api, ApiError, setCsrfToken } from '../../api/client'
import { PasswordFields, passwordErrors, USERNAME, usernameFrom } from '../../components/people/PasswordFields'
import { Button, Input, Logo, SegmentedControl, Select, initial, memberBg } from '../../components/ui'
import { isHost } from '../../lib/host'
import { CURRENCIES } from '../../lib/money'
import { isWide, useSizeClass } from '../../lib/useUrlState'
import type { SessionInfo, User } from '../../types'

// First run, from the setup code in the terminal to the Overview: the code, the household, your
// sign-in, then the currency. Nothing is saved until the last step; the server checks it all again.
const DEMO_URL = 'https://merk87.github.io/njord/demo/'
const STEPS = [
  { title: 'Setup code', detail: 'From the terminal Njord started in' },
  { title: 'Your household', detail: 'Who shares the money' },
  { title: 'Your sign-in', detail: 'How you get back in' },
  { title: 'Finishing touches', detail: 'Currency, or a look at the demo', optional: true },
] as const
type Step = 0 | 1 | 2 | 3
type Problem = { field: string; text: string }

const NOT_THE_CODE = 'That is not the setup code. Check the line in the terminal and try again.'

// In the desktop app: may phones at home open Njord? Only this computer unless the person says so.
type Reach = 'computer' | 'home'
const REACH = [
  { value: 'computer', label: 'Only this computer' },
  { value: 'home', label: 'Phones at home too' },
] as const

export default function Setup({ onDone, onSignIn }: { onDone: (user: User, next?: string) => void; onSignIn: () => void }) {
  const wide = isWide(useSizeClass())
  const [step, setStep] = useState<Step>(0)
  const [code, setCode] = useState('')
  const [people, setPeople] = useState<string[]>([''])
  const [me, setMe] = useState(0)
  const [username, setUsername] = useState('')
  const [usernameTouched, setUsernameTouched] = useState(false)
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [currency, setCurrency] = useState('GBP')
  const [reach, setReach] = useState<Reach>('computer')
  const [problems, setProblems] = useState<Problem[]>([])
  const [busy, setBusy] = useState(false)
  const [closed, setClosed] = useState(false)
  const [unreachable, setUnreachable] = useState(false)
  const [fromHost, setFromHost] = useState(false)
  const summary = useRef<HTMLDivElement>(null)

  // In the desktop app the computer itself proves who installed it: no code to fish out.
  useEffect(() => {
    if (!isHost()) return
    api
      .get<{ code: string | null }>('/host/setup-code')
      .then((r) => {
        if (!r.code) return
        setCode(r.code)
        setFromHost(true)
        setStep((s) => (s === 0 ? 1 : s))
      })
      .catch(() => undefined)
  }, [])

  const names = people.map((p) => p.trim())
  const suggested = usernameFrom(names[me] ?? '')
  const shownUsername = usernameTouched ? username : suggested
  const problem = (field: string) => problems.find((p) => p.field === field)?.text

  useEffect(() => {
    if (problems.length > 1) summary.current?.focus()
  }, [problems])

  // A request that may fail the usual ways: the code, setup already finished, or no server.
  async function send<T>(run: () => Promise<T>): Promise<T | null> {
    setBusy(true)
    try {
      return await run()
    } catch (e) {
      if (!(e instanceof ApiError)) setUnreachable(true)
      else if (e.status === 409) setClosed(true)
      else if (e.status === 403) {
        setStep(0)
        setProblems([{ field: 'code', text: NOT_THE_CODE }])
      } else setProblems([{ field: step === 3 ? 'final' : 'code', text: e.message }])
      return null
    } finally {
      setBusy(false)
    }
  }

  async function next(event?: FormEvent) {
    event?.preventDefault()
    if (busy) return
    if (step === 0) {
      if (!code.trim()) return setProblems([{ field: 'code', text: 'Type the code from the terminal.' }])
      const ok = await send(() => api.post('/setup/check', { code }).then(() => true))
      if (ok) go(1)
    } else if (step === 1) {
      const empty = names.findIndex((n) => !n)
      if (empty >= 0) return setProblems([{ field: `person-${empty}`, text: `Give person ${empty + 1} a name, or remove them.` }])
      const twice = names.find((n, i) => names.findIndex((o) => o.toLowerCase() === n.toLowerCase()) !== i)
      if (twice) return setProblems([{ field: `person-${names.lastIndexOf(twice)}`, text: `Two people are called ${twice}: give one of them another name.` }])
      if (me >= names.length) setMe(0)
      go(2)
    } else if (step === 2) {
      const found: Problem[] = []
      if (!USERNAME.test(shownUsername)) found.push({ field: 'username', text: 'The username needs 3 to 100 lowercase letters, digits, dots, dashes or underscores' })
      const pw = passwordErrors(password, confirm)
      if (pw.password) found.push({ field: 'password', text: pw.password })
      if (pw.confirm) found.push({ field: 'confirm', text: pw.confirm })
      if (found.length) return setProblems(found)
      go(3)
    } else {
      const session = await send(() => api.post<SessionInfo>('/setup', { code, people: names, me, username: shownUsername, password, currency }))
      if (session) {
        setCsrfToken(session.csrf_token)
        // Phones chosen: straight to Phones and other devices, which turns sharing on and adds one.
        // Otherwise the next page is the guided first run: Start with your statements.
        onDone(session.user, fromHost && reach === 'home' ? '/settings/devices?share=1' : '/start')
      }
    }
  }

  function go(to: Step) {
    setProblems([])
    setStep(to)
  }

  if (unreachable) {
    return (
      <Frame wide={false}>
        <Panel title="Could not reach Njord">
          <p className="text-sm text-muted">This page is open but the server stopped answering. Nothing you typed was lost.</p>
          <Where docker="Check it is running with docker compose ps." serve="Check its terminal window is still open." />
          <div className="mt-6 flex justify-end">
            <Button
              onClick={() => {
                setUnreachable(false)
                void next() // the same step again, with everything typed so far
              }}
            >
              Try again
            </Button>
          </div>
        </Panel>
      </Frame>
    )
  }
  if (closed) {
    return (
      <Frame wide={false}>
        <Panel title="Njord is already set up">
          <p className="text-sm text-muted">Someone finished setting up this household while you were here. Sign in with the username they made for you, or ask them to add one in Settings.</p>
          <div className="mt-6 flex justify-end">
            <Button onClick={onSignIn}>Go to sign in</Button>
          </div>
        </Panel>
      </Frame>
    )
  }

  const titles = ['Enter the setup code', 'Who shares the money?', 'Your sign-in', 'Finishing touches']
  return (
    <Frame wide={wide} aside={wide && <StepList step={step} />}>
      {!wide && <StepRail step={step} />}
      <form onSubmit={next} noValidate aria-labelledby="setup-title" className="rounded-tile bg-surface p-5 shadow-tile medium:p-8">
        <h2 id="setup-title" className="text-title font-semibold text-ink">
          {titles[step]}
        </h2>
        {problems.length > 1 && (
          <div ref={summary} tabIndex={-1} role="alert" className="mt-4 rounded-control bg-surface-2 p-4 text-sm outline-none">
            <p className="font-semibold text-danger">{problems.length === 2 ? 'Two things' : `${problems.length} things`} to fix before you continue</p>
            <ul className="mt-1.5 list-disc pl-5">
              {problems.map((p) => (
                <li key={p.field}>
                  <a href={`#setup-${p.field === 'confirm' ? 'password' : p.field}`} className="font-medium text-ink underline">
                    {p.text}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}

        {step === 0 && (
          <div className="mt-3 space-y-4">
            <p className="text-sm text-muted">When Njord started for the first time it printed a one-time code in its terminal. It proves you are the person who installed it.</p>
            <div className="rounded-control bg-surface-2 px-4 py-3 font-mono text-small leading-relaxed text-muted">
              <div>$ docker compose logs njord</div>
              <div>
                njord | Not set up yet. Setup code: <b className="rounded-mark bg-surface px-1.5 py-0.5 text-ink shadow-tile">XXXX-XXXX</b>
              </div>
            </div>
            <Where docker="Run docker compose logs njord in the Njord folder." serve="It is in the terminal window where scripts/serve.sh is running." />
            <Field id="code" label="Setup code" hint="8 letters and numbers. The dash is optional." error={problem('code')}>
              <Input
                id="setup-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={20}
                autoFocus
                aria-invalid={problem('code') ? true : undefined}
                aria-describedby={clsx('setup-code-hint', problem('code') && 'setup-code-error')}
                className="w-full font-mono text-question tracking-[0.18em] uppercase"
              />
            </Field>
          </div>
        )}

        {step === 1 && (
          <div className="mt-3 space-y-4">
            {fromHost && <p className="text-sm font-semibold text-ok">This computer set Njord up for you.</p>}
            <p className="text-sm text-muted">Add everyone whose accounts, pay or bills go into the household picture. Children can be added later, if ever.</p>
            <fieldset>
              <legend className="text-sm font-semibold text-ink">People</legend>
              <p className="text-small text-muted">Each person gets a colour and an initial by their place in this list.</p>
              <ul className="mt-3 space-y-2">
                {people.map((name, i) => (
                  <li key={i}>
                    <div className="flex items-center gap-2">
                      <IndexMark index={i} name={name || String(i + 1)} />
                      <Input
                        id={`setup-person-${i}`}
                        aria-label={`Person ${i + 1}`}
                        placeholder={`Person ${i + 1}`}
                        value={name}
                        maxLength={60}
                        onChange={(e) => setPeople(people.map((p, j) => (j === i ? e.target.value : p)))}
                        aria-invalid={problem(`person-${i}`) ? true : undefined}
                        aria-describedby={problem(`person-${i}`) ? `setup-person-${i}-error` : people.length === 1 ? 'setup-one-person' : undefined}
                        className="w-full min-w-0 flex-1"
                      />
                      <button
                        type="button"
                        aria-label={`Remove ${name.trim() || `person ${i + 1}`}`}
                        disabled={people.length === 1}
                        onClick={() => {
                          setPeople(people.filter((_, j) => j !== i))
                          if (me >= i && me > 0) setMe(me - 1)
                          setProblems([])
                        }}
                        className="grid size-10 shrink-0 place-items-center rounded-control border border-line text-muted hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <span aria-hidden="true">×</span>
                      </button>
                    </div>
                    {problem(`person-${i}`) && (
                      <p id={`setup-person-${i}-error`} role="alert" className="mt-1 pl-11 text-small text-danger">
                        {problem(`person-${i}`)}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
              {people.length === 1 && (
                <p id="setup-one-person" className="mt-2 text-small text-muted">
                  A household needs at least one person.
                </p>
              )}
              <Button type="button" variant="ghost" className="mt-3" onClick={() => setPeople([...people, ''])}>
                + Add a person
              </Button>
            </fieldset>
            <div className="rounded-control bg-surface-2 p-4">
              <p className="text-small text-muted">How they will appear across Njord</p>
              <div className="mt-2 inline-flex flex-wrap gap-0.5 rounded-full bg-surface p-1 shadow-tile">
                <span className="rounded-full bg-surface-2 px-3 py-1.5 text-small font-semibold text-ink">Household</span>
                {names.map(
                  (n, i) =>
                    n && (
                      <span key={i} className="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-small text-ink">
                        <IndexMark index={i} name={n} small />
                        {n}
                      </span>
                    ),
                )}
              </div>
            </div>
            <p className="text-small text-muted">You can add more later in Settings.</p>
          </div>
        )}

        {step === 2 && (
          <div className="mt-3 space-y-5">
            <p className="text-sm text-muted">Pick who you are in the household, then choose how you will sign in. Others can get their own sign-ins later.</p>
            <fieldset>
              <legend className="text-sm font-semibold text-ink">Which one are you?</legend>
              <div className="mt-2 grid gap-2 medium:grid-cols-3" role="radiogroup" aria-label="Which one are you?">
                {names.map((n, i) => (
                  <button
                    key={i}
                    type="button"
                    role="radio"
                    aria-checked={me === i}
                    onClick={() => setMe(i)}
                    className={clsx(
                      'flex items-center gap-3 rounded-tile-compact bg-surface px-4 py-3 text-left text-sm font-semibold text-ink focus-visible:outline-2 focus-visible:outline-accent',
                      me === i ? 'border-2 border-ink' : 'border border-line',
                    )}
                  >
                    <IndexMark index={i} name={n} />
                    {n}
                  </button>
                ))}
              </div>
            </fieldset>
            <Field id="username" label="Username" hint="You type this to sign in. Lowercase, no spaces." error={problem('username')}>
              <Input
                id="setup-username"
                value={shownUsername}
                onChange={(e) => {
                  setUsernameTouched(true)
                  setUsername(e.target.value.toLowerCase().replace(/\s+/g, ''))
                }}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                maxLength={100}
                aria-invalid={problem('username') ? true : undefined}
                aria-describedby={clsx('setup-username-hint', problem('username') && 'setup-username-error')}
                className="w-full"
              />
            </Field>
            <div id="setup-password">
              <PasswordFields password={password} confirm={confirm} onPassword={setPassword} onConfirm={setConfirm} errors={{ password: problem('password') && 'Use 12 or more characters. A few unrelated words work well.', confirm: problem('confirm') && 'This does not match the password above.' }} />
            </div>
            <div className="rounded-control bg-surface-2 p-4 text-sm">
              <p className="font-semibold text-ink">Njord cannot recover this password.</p>
              <p className="mt-1 text-muted">There is no reset email and no reset in the app. Keep it in your password manager. If it is lost, someone with access to the server can set a new one from the command line.</p>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="mt-3 space-y-5">
            <p className="text-sm text-muted">Both are optional. The defaults suit most households in the UK.</p>
            <Field id="currency" label="Reporting currency" hint="Every total is shown in it. Other currencies are converted at the rate for their own date. You can change it later in Settings." error={undefined}>
              <Select id="setup-currency" value={currency} onChange={(e) => setCurrency(e.target.value)} aria-describedby="setup-currency-hint" className="w-full medium:w-64">
                {CURRENCIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </Field>
            {fromHost && (
              <div>
                <p className="text-sm font-semibold text-ink">Who can open Njord</p>
                <SegmentedControl label="Who can open Njord" options={REACH} value={reach} onChange={setReach} className="mt-2" />
                <p className="mt-2 text-sm text-muted">
                  {reach === 'computer'
                    ? 'Njord stays on this computer. You can let phones in later from Settings, Phones and other devices.'
                    : 'iPhones, iPads and other computers on your home Wi-Fi open Njord once you add each one with a QR code; Android phones will need the Njord app. Nothing is shared beyond your home network, and you can turn it off in Settings.'}
                </p>
              </div>
            )}
            <div className="rounded-control border border-line p-4 text-sm">
              <p className="font-semibold text-ink">Want to look around first?</p>
              <p className="mt-1 text-muted">
                Alex and Sam, a made-up household with a year of accounts and statements, are on Njord’s website, so every screen has something in it.{' '}
                <a href={DEMO_URL} target="_blank" rel="noopener noreferrer" className="font-semibold text-ink underline underline-offset-2">
                  Open the demo in a new tab
                </a>
                . Nothing from here goes there.
              </p>
            </div>
          </div>
        )}

        {problem('final') && (
          <p role="alert" className="mt-6 text-sm text-danger">
            {problem('final')}
          </p>
        )}
        <div className="mt-8 flex items-center justify-between gap-3">
          {step > 0 ? (
            <Button type="button" variant="ghost" onClick={() => go((step - 1) as Step)}>
              Back
            </Button>
          ) : (
            <span />
          )}
          <Button type="submit" disabled={busy}>
            {busy ? 'One moment…' : step === 2 ? 'Create my sign-in' : step === 3 ? 'Finish setup' : 'Continue'}
          </Button>
        </div>
      </form>
    </Frame>
  )
}

function Frame({ wide, aside, children }: { wide: boolean; aside?: ReactNode; children: ReactNode }) {
  return (
    <main className="min-h-screen bg-page px-4 py-8 text-ink medium:px-6 expanded:py-16">
      <div className={clsx('mx-auto', wide ? 'grid max-w-5xl grid-cols-[minmax(0,20rem)_minmax(0,1fr)] gap-12' : 'max-w-xl')}>
        {aside ?? (
          <div className="mb-6">
            <Logo variant="lockup" className="h-8" />
          </div>
        )}
        <div>{children}</div>
      </div>
    </main>
  )
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-labelledby="setup-title" className="rounded-tile bg-surface p-5 shadow-tile medium:p-8">
      <h1 id="setup-title" className="text-title font-semibold text-ink">
        {title}
      </h1>
      <div className="mt-3">{children}</div>
    </section>
  )
}

// Wide screens: the four steps, in the style of the Overview's first-run checklist.
function StepList({ step }: { step: Step }) {
  return (
    <div>
      <Logo variant="lockup" className="h-8" />
      <h1 className="mt-8 text-title font-semibold text-ink">Set up Njord</h1>
      <p className="mt-1 text-sm text-muted">Four short steps. Everything you type stays on this computer.</p>
      <ol className="mt-6 space-y-1">
        {STEPS.map((s, i) => (
          <li key={s.title} aria-current={i === step ? 'step' : undefined} className={clsx('flex items-start gap-3 rounded-control px-3 py-2.5', i === step && 'bg-surface')}>
            <span aria-hidden="true" className={clsx('grid size-6 shrink-0 place-items-center rounded-full text-small font-bold', i < step ? 'bg-ok text-page' : i === step ? 'bg-ink text-page' : 'bg-surface-2 text-muted')}>
              {i < step ? '✓' : i + 1}
            </span>
            <span>
              <span className="block text-sm font-semibold text-ink">
                {s.title}
                {'optional' in s && <span className="font-normal text-muted"> (optional)</span>}
                {i < step && <span className="sr-only"> (done)</span>}
              </span>
              <span className="block text-small text-muted">{s.detail}</span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

// Phones and tablets: "Step 2 of 4" and a four-part rail.
function StepRail({ step }: { step: Step }) {
  return (
    <div className="mb-4">
      <p className="text-small font-semibold text-muted">Step {step + 1} of 4</p>
      <div aria-hidden="true" className="mt-2 grid grid-cols-4 gap-1">
        {STEPS.map((s, i) => (
          <span key={s.title} className={clsx('h-1.5 rounded-full', i <= step ? 'bg-ink' : 'bg-surface-2')} />
        ))}
      </div>
    </div>
  )
}

function Field({ id, label, hint, error, children }: { id: string; label: string; hint: string; error?: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={`setup-${id}`} className="block text-sm font-semibold text-ink">
        {label}
      </label>
      <p id={`setup-${id}-hint`} className="text-small text-muted">
        {hint}
      </p>
      <div className="mt-1.5">{children}</div>
      {error && (
        <p id={`setup-${id}-error`} role="alert" className="mt-1 text-small text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

// Where the code (or the server) is, for both ways of starting Njord.
function Where({ docker, serve }: { docker: string; serve: string }) {
  return (
    <dl className="grid gap-2 text-small text-muted medium:grid-cols-2">
      <div>
        <dt className="font-semibold text-ink">Docker</dt>
        <dd>{docker}</dd>
      </div>
      <div>
        <dt className="font-semibold text-ink">serve.sh</dt>
        <dd>{serve}</dd>
      </div>
    </dl>
  )
}

// A person's colour and initial by their place in the list, before they have an id.
function IndexMark({ index, name, small }: { index: number; name: string; small?: boolean }) {
  return (
    <span aria-hidden="true" className={clsx('inline-grid shrink-0 place-items-center font-bold text-page', small ? 'size-4 rounded-mark text-label' : 'size-9 rounded-control text-sm', memberBg(index))}>
      {initial(name)}
    </span>
  )
}
