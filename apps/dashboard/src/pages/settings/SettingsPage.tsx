import clsx from 'clsx'
import { useState, type FormEvent, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { api, errorText } from '../../api/client'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, ConfirmDelete, ErrorText, Input, Label, MoneyRow, ROW, RowTable, SegmentedControl, Select } from '../../components/ui'
import { isDemo, NOTHING_SAVED } from '../../demo/mode'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { CURRENCIES } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { isWide, useSizeClass } from '../../lib/useUrlState'
import { useTheme, type ThemePreference } from '../../theme'
import type { FxRate } from '../../types'
import { isHost } from '../../lib/host'
import { Devices } from './Devices'
import { Fetching } from './Fetching'
import { GeneralCurrency } from './GeneralCurrency'
import { ImportFormats } from './ImportFormats'
import { HouseholdPeople } from './People'
import { SignInSecurity } from './Security'

export const SECTIONS = [
  { id: 'household', title: 'Household and people', hint: 'Who shares the money' },
  { id: 'devices', title: 'Phones and other devices', hint: 'Share at home, add a device' },
  { id: 'appearance', title: 'Appearance and currency', hint: 'Light or dark, the general currency' },
  { id: 'rates', title: 'Exchange rates', hint: 'Rates for other currencies' },
  { id: 'formats', title: 'Import formats', hint: 'Banks whose CSV Njord has learned' },
  { id: 'data', title: 'Your data', hint: 'Downloads and backups' },
  { id: 'security', title: 'Sign-in and security', hint: 'Who is signed in, signing out' },
] as const
type Section = (typeof SECTIONS)[number]['id']

// People, appearance, rates, your data, sign-in. /settings/:section
// Phones and other devices only where it can work: the desktop app (and the demo, to show it).
const visibleSections = () => SECTIONS.filter((s) => s.id !== 'devices' || isHost() || isDemo())

export default function SettingsPage() {
  const { section } = useParams()
  const sections = visibleSections()
  const wide = isWide(useSizeClass())
  const chosen = sections.find((s) => s.id === section)?.id
  const current: Section | null = chosen ?? (wide ? 'household' : null)
  const title = sections.find((s) => s.id === current)?.title

  if (!current) {
    return (
      <>
        <PageHeader title="Settings" />
        <Card>
          <RowTable columns="grid-cols-[minmax(0,1fr)_1rem]" className="divide-y divide-line">
            {sections.map((s) => (
              <li key={s.id} className={ROW}>
                <MoneyRow href={`/settings/${s.id}`} link={RouterLink} title={s.title} secondary={s.hint} chevron />
              </li>
            ))}
          </RowTable>
        </Card>
      </>
    )
  }

  const body: Record<Section, ReactNode> = {
    household: <HouseholdPeople />,
    devices: <Devices />,
    appearance: <Appearance />,
    rates: (
      <div className="space-y-4">
        <Rates />
        <Fetching />
      </div>
    ),
    formats: <ImportFormats />,
    data: <YourData />,
    security: <SignInSecurity />,
  }
  return (
    <>
      <PageHeader title={wide ? 'Settings' : (title ?? 'Settings')} back={wide ? undefined : { label: 'Settings', href: '/settings' }} />
      <div className="grid grid-cols-12 gap-6">
        {wide && (
          <nav aria-label="Settings" className="col-span-3">
            <ul className="space-y-1">
              {sections.map((s) => (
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

function Appearance() {
  const { preference, setPreference } = useTheme()
  return (
    <div className="space-y-4">
      <Card title="Appearance">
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
      </Card>
      <GeneralCurrency />
    </div>
  )
}

// Exchange rates.
function Rates() {
  const rates = useApi<FxRate[]>('/fx-rates')
  const { currency } = useHousehold() // rates are typed into the general currency
  const [date, setDate] = useState(() => isoDate(now()))
  const [chosenBase, setBase] = useState<string | null>(null)
  const others = CURRENCIES.filter((c) => c !== currency)
  const base = chosenBase && chosenBase !== currency ? chosenBase : others.includes('USD') ? 'USD' : others[0]
  const [rate, setRate] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function saveRate(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      await api.post('/fx-rates', { as_of: date, base, quote: currency, rate })
      setRate('')
      rates.reload()
    } catch (e) {
      setError(errorText(e))
    }
  }
  async function removeRate(id: number) {
    setError(null)
    try {
      await api.delete(`/fx-rates/${id}`)
      rates.reload()
    } catch (e) {
      setError(errorText(e))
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
            {others.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </Select>
        </Label>
        <Label text={`Rate (${currency} per 1 unit)`}>
          <Input kind="fx" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="0.79" required />
        </Label>
        <Button type="submit">Save rate</Button>
      </form>
      {error && <ErrorText>{error}</ErrorText>}
      <p className="mt-2 text-small text-muted">Past figures use the rate in force on their own date. Adding a newer rate never changes history. A day with no rate for a currency is flagged.</p>
      {/* Date, pair, rate, Delete; in a narrow box the pair sits under the date. */}
      <RowTable columns="grid-cols-[minmax(0,1fr)_auto_auto] @md:grid-cols-[7rem_minmax(0,1fr)_auto_auto]" className="mt-3 divide-y divide-line">
        {(rates.data ?? []).slice(0, 20).map((r) => (
          <li key={r.id} className={clsx(ROW, 'items-center gap-y-1 py-2 text-sm')}>
            <span className="text-ink">{longDate(r.as_of)}</span>
            <span className="col-start-1 row-start-2 text-muted @md:col-start-auto @md:row-start-auto">
              {r.base}/{r.quote}
            </span>
            <span className="figure text-right text-ink">{r.rate}</span>
            <span className="justify-self-end">
              <ConfirmDelete label={`Delete ${r.base}/${r.quote} rate of ${longDate(r.as_of)}`} onConfirm={() => void removeRate(r.id)} />
            </span>
          </li>
        ))}
      </RowTable>
    </Card>
  )
}

function CopyLine({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex items-center gap-2">
      <pre className="min-w-0 flex-1 overflow-x-auto rounded-control bg-surface-2 p-2 text-small text-ink">{text}</pre>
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

// Your data: downloads and the backup commands.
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
          <p className="mt-2 text-small text-muted">{NOTHING_SAVED}</p>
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
      {/* The README's commands, for both ways of installing: the browser cannot tell which. */}
      <div className="mt-5 space-y-2 text-sm text-muted">
        <p>Encrypted backups are made from the command line so the passphrase never passes through the browser. With Docker:</p>
        <CopyLine text="docker compose run --rm njord backup --out /data/backups/njord.njordbak" />
        <p>Without Docker, from the folder Njord is in:</p>
        <CopyLine text="apps/core/.venv/bin/python -m njord.cli backup --out ~/njord-backup.njordbak" />
        <p>A restore always makes a new file and checks it first:</p>
        <CopyLine text="apps/core/.venv/bin/python -m njord.cli restore --from FILE --to restored.db" />
      </div>
      {isDemo() ? (
        <div className="mt-5 rounded-control bg-surface-2 p-3 text-sm text-ink">
          <p className="font-semibold">Use Njord with your own money</p>
          <p className="mt-1 text-muted">It runs on your own computer. With Docker, from a copy of the project:</p>
          <div className="mt-2">
            <CopyLine text="docker compose up -d" />
          </div>
          <p className="mt-2 text-muted">
            Then open http://localhost:8090 and follow the four setup steps.{' '}
            <a href="https://github.com/Merk87/njord#readme" className="font-semibold text-ink underline underline-offset-2">
              How to install it
            </a>
          </p>
        </div>
      ) : (
        meta?.is_demo && (
        <div className="mt-5 rounded-control bg-surface-2 p-3 text-sm text-ink">
          <p className="font-semibold">Removing the demo household</p>
          <p className="mt-1 text-muted">The demo lives in its own database. To start with your own money, point Njord at a new database file (the NJORD_DB_PATH setting) and run:</p>
          <div className="mt-2">
            <CopyLine text="apps/core/.venv/bin/python -m njord.cli init-db" />
          </div>
        </div>
        )
      )}
    </Card>
  )
}
