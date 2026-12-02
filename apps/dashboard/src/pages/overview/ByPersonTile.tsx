import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, MoneyRow, PersonMark, SkeletonRows, memberBg, personIndex } from '../../components/ui'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { Member, Overview } from '../../types'

function useMemberOverview(id: number | undefined, start: string, end: string) {
  return useApi<Overview>(id === undefined ? null : `/reports/overview?view=member:${id}&start=${start}&end=${end}`)
}

// Each person's own accounts plus their share of joint ones; the bar shows how the household's
// net worth splits between them. Selecting a person switches the page to them.
export function ByPersonTile({ members, start, end }: { members: Member[]; start: string; end: string }) {
  // Hooks need a fixed count: households with more than four people show the first four here.
  const a = useMemberOverview(members[0]?.id, start, end)
  const b = useMemberOverview(members[1]?.id, start, end)
  const c3 = useMemberOverview(members[2]?.id, start, end)
  const d = useMemberOverview(members[3]?.id, start, end)
  const results = [a, b, c3, d].slice(0, Math.min(4, members.length))
  const rows = members.slice(0, 4).map((m, i) => ({ m, data: results[i]?.data && results[i].data!.kpis ? results[i].data : null }))
  const loading = rows.some((r) => !r.data)
  const total = rows.reduce((sum, r) => sum + Math.max(0, r.data?.kpis.net_worth ?? 0), 0)
  return (
    <Card title="By person" className="h-full">
      {loading ? (
        <SkeletonRows rows={members.length} />
      ) : (
        <>
          <ul className="divide-y divide-line">
            {rows.map(({ m, data }) => {
              const change = data!.kpis.change_vs_previous_month
              return (
                <li key={m.id}>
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
          </ul>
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
