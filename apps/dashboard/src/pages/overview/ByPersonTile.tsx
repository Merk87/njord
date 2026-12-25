import clsx from 'clsx'
import { useCallback, useEffect, useState } from 'react'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, MoneyRow, PersonMark, ROW, RowTable, SkeletonRows, memberBg, personIndex } from '../../components/ui'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { Member, Overview } from '../../types'

// Loads one person's figures and hands them up; one per person, so any number of people works.
function PersonFigures({ id, start, end, onData }: { id: number; start: string; end: string; onData: (id: number, data: Overview) => void }) {
  const res = useApi<Overview>(`/reports/overview?view=member:${id}&start=${start}&end=${end}`)
  useEffect(() => {
    if (res.data?.kpis) onData(id, res.data)
  }, [id, res.data, onData])
  return null
}

// Each person's own accounts plus their share of joint ones; the bar shows how the household's
// net worth splits between them. Selecting a person switches the page to them.
export function ByPersonTile({ members, start, end }: { members: Member[]; start: string; end: string }) {
  const [figures, setFigures] = useState<Record<number, Overview>>({})
  const keep = useCallback((id: number, data: Overview) => setFigures((f) => (f[id] === data ? f : { ...f, [id]: data })), [])
  const rows = members.map((m) => ({ m, data: figures[m.id] ?? null }))
  const loading = rows.some((r) => !r.data)
  // Display only: each person's share of the bar (the figures themselves come from the server).
  const total = rows.reduce((sum, r) => sum + Math.max(0, r.data?.kpis.net_worth ?? 0), 0)
  return (
    <Card title="By person" className="h-full">
      {members.map((m) => (
        <PersonFigures key={m.id} id={m.id} start={start} end={end} onData={keep} />
      ))}
      {loading ? (
        <SkeletonRows rows={members.length} />
      ) : (
        <>
          <RowTable columns="grid-cols-[auto_minmax(0,1fr)_auto]" className="divide-y divide-line">
            {rows.map(({ m, data }) => {
              const change = data!.kpis.change_vs_previous_month
              return (
                <li key={m.id} className={ROW}>
                  <MoneyRow
                    href={`/?view=member:${m.id}`}
                    link={RouterLink}
                    marker={<PersonMark people={members} id={m.id} name={m.name} size="md" />}
                    title={<span className="font-semibold">{m.name}</span>}
                    secondary="Own accounts and their share of joint ones"
                    amount={formatWhole(data!.kpis.net_worth, data!.reporting_currency)}
                    after={
                      change !== null && (
                        <span className={clsx('figure', change > 0 ? 'text-ok' : change < 0 ? 'text-danger' : 'text-muted')}>
                          {formatWhole(change, data!.reporting_currency, { sign: true })}
                        </span>
                      )
                    }
                  />
                </li>
              )
            })}
          </RowTable>
          {total > 0 && (
            <div aria-hidden="true" className="mt-3 flex h-2 gap-0.5 overflow-hidden rounded-full">
              {rows.map(({ m, data }) => (
                <span key={m.id} className={memberBg(personIndex(members, m.id))} style={{ width: `${(Math.max(0, data!.kpis.net_worth) * 100) / total}%` }} />
              ))}
            </div>
          )}
        </>
      )}
    </Card>
  )
}
