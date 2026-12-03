import { useState, type FormEvent } from 'react'
import { api, errorText } from '../../api/client'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Button, Card, ConfirmDelete, EmptyState, ErrorState, ErrorText, Input, Label, Meter, Modal, Select, SkeletonRows } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { now } from '../../lib/clock'
import { isoDate, monthShortYear } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { Account, Goal } from '../../types'

export default function Goals({ adding, onAdding }: { adding: boolean; onAdding: (on: boolean) => void }) {
  const { currency } = useHousehold()
  const goals = useApi<Goal[]>('/goals')
  const accounts = useApi<Account[]>('/accounts')
  const [error, setError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [target, setTarget] = useState('')
  const [date, setDate] = useState(() => isoDate(new Date(now().getFullYear() + 1, now().getMonth(), 28)))
  const [account, setAccount] = useState('none')
  const [current, setCurrent] = useState('0')
  const assets = (accounts.data ?? []).filter((a) => a.kind === 'asset' && a.status === 'active')
  const list = Array.isArray(goals.data) ? goals.data : null

  async function add(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError('Give the goal a name')
    if (!isValidAmount(target, currency) || !isValidAmount(current, currency)) return setError(`Enter valid ${currency} amounts`)
    setError(null)
    try {
      await api.post('/goals', { name, target, target_date: date, account_id: account === 'none' ? null : Number(account), current })
      setName('')
      setTarget('')
      onAdding(false)
      goals.reload()
    } catch (e) {
      setError(errorText(e))
    }
  }

  async function remove(id: number) {
    try {
      await api.delete(`/goals/${id}`)
      goals.reload()
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <>
      {error && !adding && <ErrorText>{error}</ErrorText>}
      {goals.error && !list && <ErrorState onRetry={goals.reload} />}
      {!list && !goals.error && <SkeletonRows rows={4} />}
      {list && list.length === 0 && (
        <Card>
          <EmptyState action={{ label: 'Add a goal', onClick: () => onAdding(true) }}>No goals yet. Pick a target and a date; Njord says whether you are on track and what would fix it.</EmptyState>
        </Card>
      )}
      {list && list.length > 0 && (
        <ul className="grid gap-4 medium:grid-cols-2 large:grid-cols-3">
          {list.map((g) => (
            <li key={g.id}>
              <section aria-label={g.name} className="h-full rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="text-heading font-semibold text-ink">{g.name}</h2>
                  {g.rate_missing ? <Badge tone="warn">No rate</Badge> : <Badge tone={g.on_track ? 'ok' : 'warn'}>{g.on_track ? 'On track' : 'Behind'}</Badge>}
                </div>
                <p className="text-small text-muted">
                  {formatWhole(g.goal_target_minor, g.goal_currency)} by {monthShortYear(g.target_date)}
                  {g.account_name ? `, in ${g.account_name}` : ''}
                </p>
                {g.rate_missing || g.current_minor === null || g.target_minor === null ? (
                  <p className="mt-3 text-sm text-ink">
                    There is no {g.goal_currency} to {g.currency} rate yet, so Njord cannot weigh this goal. Add one in{' '}
                    <RouterLink href="/settings/rates" className="font-semibold underline underline-offset-2">
                      Exchange rates
                    </RouterLink>
                    .
                  </p>
                ) : (
                  <>
                    <p className="figure mt-3 text-title text-ink">{formatWhole(g.current_minor, g.currency)}</p>
                    <Meter className="mt-2" label={`${g.name} progress`} value={g.current_minor} max={g.target_minor} valueText={`${formatWhole(g.current_minor, g.currency)} of ${formatWhole(g.target_minor, g.currency)}`} fillClassName={g.on_track ? 'bg-ok' : 'bg-warn'} />
                    <p className="mt-3 text-sm text-ink">
                      {g.on_track
                        ? `On track: it reaches ${formatWhole(g.projected_minor ?? 0, g.currency)} by then.`
                        : `${formatWhole(g.extra_monthly_minor ?? 0, g.currency)} a month more needed.`}
                    </p>
                    <p className="text-label text-muted">From scratch it would take {formatWhole(g.required_monthly_minor ?? 0, g.currency)} a month for {g.months} months.</p>
                    {g.goal_currency !== g.currency && <p className="text-label text-muted">Made in {g.goal_currency}; weighed in {g.currency} at today’s rate.</p>}
                  </>
                )}
                <div className="mt-3">
                  <ConfirmDelete label={`Delete ${g.name}`} onConfirm={() => void remove(g.id)} />
                </div>
              </section>
            </li>
          ))}
        </ul>
      )}
      {adding && (
        <Modal title="Add a goal" onClose={() => onAdding(false)}>
          <form onSubmit={add} className="grid gap-3 medium:grid-cols-2">
            <Label text="Goal"><Input kind="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="House deposit" maxLength={120} /></Label>
            <Label text={`Target (${currency})`}><Input kind="money" currency={currency} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="20,000.00" /></Label>
            <Label text="By"><Input type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></Label>
            <Label text="Saved in">
              <Select value={account} onChange={(e) => setAccount(e.target.value)}>
                <option value="none">A figure I type</option>
                {assets.map((a) => <option key={a.id} value={a.id}>{`${a.name} (${a.institution})`}</option>)}
              </Select>
            </Label>
            {account === 'none' && <Label text={`Already saved (${currency})`}><Input kind="money" currency={currency} value={current} onChange={(e) => setCurrent(e.target.value)} /></Label>}
            {error && <div className="medium:col-span-2"><ErrorText>{error}</ErrorText></div>}
            <div className="medium:col-span-2"><Button type="submit">Add goal</Button></div>
          </form>
        </Modal>
      )}
    </>
  )
}
