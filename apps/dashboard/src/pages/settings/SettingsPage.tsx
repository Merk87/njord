import clsx from 'clsx'
import { useState, type FormEvent, type ReactNode } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import { useAuth } from '../../auth'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, ConfirmDelete, ErrorText, Input, Label, MoneyRow, PersonMark, SegmentedControl, Select } from '../../components/ui'
import { isDemo, NOTHING_SAVED } from '../../demo/mode'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { CURRENCIES } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { isWide, useSizeClass } from '../../lib/useUrlState'
import { useTheme, type ThemePreference } from '../../theme'
import type { FxRate } from '../../types'

export const SECTIONS = [
  { id: 'household', title: 'Household and people', hint: 'Who shares the money' },
  { id: 'appearance', title: 'Appearance', hint: 'Light or dark, reporting currency' },
  { id: 'rates', title: 'Exchange rates', hint: 'Rates for other currencies' },
  { id: 'data', title: 'Your data', hint: 'Downloads and backups' },
  { id: 'security', title: 'Sign-in and security', hint: 'Who is signed in, signing out' },
] as const
type Section = (typeof SECTIONS)[number]['id']

// People, appearance, rates, your data, sign-in. /settings/:section
export default function SettingsPage() {
  const { section } = useParams()
  const wide = isWide(useSizeClass())
  const chosen = SECTIONS.find((s) => s.id === section)?.id
  const current: Section | null = chosen ?? (wide ? 'household' : null)
  const title = SECTIONS.find((s) => s.id === current)?.title

  if (!current) {
    return (
      <>
        <PageHeader title="Settings" />
        <Card>
          <ul className="divide-y divide-line">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <MoneyRow href={`/settings/${s.id}`} link={RouterLink} title={s.title} secondary={s.hint} chevron />
              </li>
            ))}
          </ul>
        </Card>
      </>
    )
  }

  const body: Record<Section, ReactNode> = {
    household: <Household />,
    appearance: <Appearance />,
    rates: <Rates />,
    data: <YourData />,
    security: <Security />,
  }
  return (
    <>
      <PageHeader title={wide ? 'Settings' : (title ?? 'Settings')} back={wide ? undefined : { label: 'Settings', href: '/settings' }} />
      <div className="grid grid-cols-12 gap-6">
        {wide && (
          <nav aria-label="Settings" className="col-span-3">
            <ul className="space-y-1">
              {SECTIONS.map((s) => (
                <li key={s.id}>
                  <RouterLink
                    href={`/settings/${s.id}`}
                    aria-current={s.id === current ? 'page' : undefined}
                    className={clsx('block rounded-control px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-accent', s.id === current ? 'bg-surface font-semibold text-ink shadow-tile' : 'text-ink hover:bg-surface-2')}
                  >
                    {s.title}
                  </RouterLink>
                </li>
              ))}
            </ul>
          </nav>
        )}
        <div className={wide ? 'col-span-9 max-w-3xl space-y-4' : 'col-span-12 space-y-4'}>{body[current]}</div>
      </div>
    </>
  )
}

function Household() {
  const { members } = useHousehold()
  const { state } = useAuth()
  return (
    <Card title="Household and people">
      <ul className="divide-y divide-line">
        {members.map((m) => (
          <li key={m.id} className="flex items-center gap-3 py-2.5 text-sm">
            <PersonMark people={members} id={m.id} name={m.name} size="md" />
            <span className="text-ink">{m.name}</span>
            {state.status === 'authed' && state.user.member_id === m.id && <span className="text-[13px] text-muted">signed in as {state.user.username}</span>}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[13px] text-muted">Each person has a colour and an initial everywhere their money appears. Sign-ins for a person are added with the command line (`python -m njord.cli create-user`).</p>
    </Card>
  )
}

function Appearance() {
  const { preference, setPreference } = useTheme()
  const { currency } = useHousehold()
  return (
    <Card title="Appearance">
      <div className="space-y-4">
        <div>
          <p className="mb-2 text-sm text-ink">Theme</p>
          <SegmentedControl<ThemePreference>
            label="Theme"
            options={[
              { value: 'system', label: 'Match this device' },
              { value: 'light', label: 'Light' },
              { value: 'dark', label: 'Dark' },
            ]}
            value={preference}
            onChange={setPreference}
          />
        </div>
        <div>
          <p className="text-sm text-ink">Reporting currency</p>
          <p className="text-[13px] text-muted">{currency}. Every total is shown in it; other currencies are converted at the rate of their own date. It is set when Njord is installed.</p>
        </div>
      </div>
    </Card>
  )
}

// Exchange rates (moved from the old Settings page).
function Rates() {
  const rates = useApi<FxRate[]>('/fx-rates')
  const [date, setDate] = useState(() => isoDate(now()))
  const [base, setBase] = useState('USD')
  const [rate, setRate] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function saveRate(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      await api.post('/fx-rates', { as_of: date, base, quote: 'GBP', rate })
      setRate('')
      rates.reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    }
  }
  async function removeRate(id: number) {
    setError(null)
    try {
      await api.delete(`/fx-rates/${id}`)
      rates.reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    }
  }

  return (
    <Card title="Exchange rates">
      <form onSubmit={saveRate} className="grid gap-3 medium:grid-cols-2 expanded:grid-cols-4 expanded:items-end">
        <Label text="Date">
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        </Label>
        <Label text="From currency">
          <Select value={base} onChange={(e) => setBase(e.target.value)}>
            {CURRENCIES.filter((c) => c !== 'GBP').map((c) => (
              <option key={c}>{c}</option>
            ))}
          </Select>
        </Label>
        <Label text="Rate (GBP per 1 unit)">
          <Input kind="fx" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="0.79" required />
        </Label>
        <Button type="submit">Save rate</Button>
      </form>
      {error && <ErrorText>{error}</ErrorText>}
      <p className="mt-2 text-[13px] text-muted">Past figures use the rate in force on their own date. Adding a newer rate never changes history. A day with no rate for a currency is flagged.</p>
      <ul className="mt-3 divide-y divide-line">
        {(rates.data ?? []).slice(0, 20).map((r) => (
          <li key={r.id} className="flex items-center gap-3 py-2 text-sm">
            <span className="w-28 text-ink">{longDate(r.as_of)}</span>
            <span className="text-muted">
              {r.base}/{r.quote}
            </span>
            <span className="figure ml-auto text-ink">{r.rate}</span>
            <ConfirmDelete label={`Delete ${r.base}/${r.quote} rate of ${longDate(r.as_of)}`} onConfirm={() => void removeRate(r.id)} />
          </li>
        ))}
      </ul>
    </Card>
  )
}

function CopyLine({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex items-center gap-2">
      <pre className="min-w-0 flex-1 overflow-x-auto rounded-control bg-surface-2 p-2 text-[13px] text-ink">{text}</pre>
      <Button
        variant="ghost"
        aria-label={`Copy: ${text}`}
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => setCopied(true), () => setCopied(false))
        }}
      >
        {copied ? 'Copied' : 'Copy'}
      </Button>
    </div>
  )
}

// Your data (moved from the old Settings page): downloads and the backup commands.
function YourData() {
  const { meta } = useHousehold()
  return (
    <Card title="Your data">
      <p className="text-sm text-ink">Everything stays on this computer.</p>
      {isDemo() ? (
        <>
          <div className="mt-3 flex flex-wrap gap-3 text-sm">
            <Button variant="ghost" disabled>
              Export JSON
            </Button>
            <Button variant="ghost" disabled>
              Export CSV
            </Button>
          </div>
          <p className="mt-2 text-[13px] text-muted">{NOTHING_SAVED}</p>
        </>
      ) : (
        <div className="mt-3 flex flex-wrap gap-3 text-sm">
          <a className="rounded-control border border-line bg-surface px-3.5 py-2 font-semibold text-ink hover:bg-surface-2" href="/api/export/json" download>
            Export JSON
          </a>
          <a className="rounded-control border border-line bg-surface px-3.5 py-2 font-semibold text-ink hover:bg-surface-2" href="/api/export/csv" download>
            Export CSV
          </a>
        </div>
      )}
      <div className="mt-5 space-y-2 text-sm text-muted">
        <p>Encrypted backups are made from the command line so the passphrase never passes through the browser:</p>
        <CopyLine text="python -m njord.cli backup --out ~/backups/njord.njordbak" />
        <p>Restore to a new file with the command below. Backups are verified when restored.</p>
        <CopyLine text="python -m njord.cli restore --from FILE --to NEW.db" />
      </div>
      {meta?.is_demo && (
        <div className="mt-5 rounded-control bg-surface-2 p-3 text-sm text-ink">
          <p className="font-semibold">Removing the demo household</p>
          <p className="mt-1 text-muted">The demo lives in its own database. To start with your own money, point Njord at a new database file (the NJORD_DB_PATH setting) and run:</p>
          <div className="mt-2">
            <CopyLine text="python -m njord.cli init-db" />
          </div>
        </div>
      )}
    </Card>
  )
}

function Security() {
  const { state, signOut } = useAuth()
  return (
    <Card title="Sign-in and security">
      {state.status === 'authed' && (
        <p className="text-sm text-ink">
          Signed in as {state.user.username} ({state.user.member_name}).
        </p>
      )}
      <p className="mt-2 text-[13px] text-muted">A session ends when you sign out or after a fixed number of hours. Njord cannot change a password yet; new sign-ins are made with the command line (`create-user`).</p>
      {!isDemo() && (
        <Button variant="ghost" className="mt-3" onClick={() => void signOut()}>
          Sign out
        </Button>
      )}
    </Card>
  )
}
