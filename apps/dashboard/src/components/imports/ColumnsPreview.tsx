import clsx from 'clsx'
import type { ReactNode } from 'react'
import { dayMonth, dayMonthLong } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { ColumnRole, FormatPreview } from '../../types'

const TAGS: Record<ColumnRole, string> = {
  date: 'Date',
  description: 'Description',
  money_in: 'Money in',
  money_out: 'Money out',
  signed: 'Amount',
  value: 'Amount',
  direction: 'Direction',
  balance: 'Balance',
  account: 'Account',
  category: 'Category',
}

// A money figure in the file's currency; an unknown currency is shown as two decimal places with its code.
export function money(minor: number, currency: string, sign = true): string {
  try {
    return formatMinor(minor, currency, { sign })
  } catch {
    return formatMinor(minor, 'GBP', { sign }).replace('£', `${currency} `)
  }
}

const numeric = /^[-+−£$€\d.,\s]+$/

// The file as it is: each column tagged with the job Njord gave it, and the first rows as they are.
export function FileTable({ preview, peek, warnRoles }: { preview: FormatPreview; peek: string[][]; warnRoles: ColumnRole[] }) {
  return (
    <div className="overflow-x-auto rounded-control bg-surface-2">
      <table aria-label="The file, first rows as they are" className="w-full border-separate border-spacing-0 text-small">
        <thead>
          <tr>
            {preview.columns.map((c, i) => (
              <th key={i} scope="col" className="px-2.5 pt-2.5 pb-1 text-left align-bottom font-normal">
                <span className={clsx('block w-fit rounded-full px-2 py-0.5 text-label font-semibold', c.role === null ? 'border border-line text-muted' : warnRoles.includes(c.role) ? 'bg-warn text-page' : 'bg-ink text-page')}>
                  {c.role === null ? 'Not used' : TAGS[c.role]}
                </span>
                <span className="mt-1 block font-mono text-label text-muted">{c.name}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {peek.map((cells, r) => (
            <tr key={r}>
              {preview.columns.map((_, i) => (
                <td key={i} className={clsx('border-t border-line px-2.5 py-1.5 font-mono text-label text-ink', numeric.test(cells[i] ?? '') && 'figure text-right')}>
                  {cells[i] ?? ''}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// The rows as Njord reads them: signed amounts and the balance each one leaves, with the rows that
// do not add up marked in words as well as colour.
export function ReadingTable({ preview, currency }: { preview: FormatPreview; currency: string }) {
  const bad = new Set(preview.balance_check.bad_lines)
  return (
    <table aria-label="As Njord reads them" className="w-full text-sm">
      <thead>
        <tr className="text-left text-small text-muted">
          <th scope="col" className="py-1 pr-2 font-normal">Date</th>
          <th scope="col" className="py-1 pr-2 font-normal">Description</th>
          <th scope="col" className="py-1 text-right font-normal">Amount</th>
        </tr>
      </thead>
      <tbody>
        {preview.rows.map((r) => {
          const off = bad.has(r.line)
          return (
            <tr key={r.line} className={clsx('border-t border-line align-top', off && 'bg-danger/10')}>
              <td className={clsx('py-2 pr-2 whitespace-nowrap text-muted', off && 'border-l-2 border-danger pl-2')}>{r.posted_on ? dayMonth(r.posted_on) : '—'}</td>
              <td className="min-w-0 py-2 pr-2 break-words text-ink">{r.description}</td>
              <td className="py-2 text-right">
                {r.error ? (
                  <span className="block text-small text-danger">Not read: {r.error}</span>
                ) : (
                  <>
                    <span className={clsx('figure block font-semibold', r.amount_minor !== null && r.amount_minor > 0 ? 'text-ok' : 'text-ink')}>{r.amount_minor === null ? '—' : money(r.amount_minor, currency)}</span>
                    {r.balance_minor !== null && (
                      <span className={clsx('figure block text-small', off ? 'text-danger' : 'text-muted')}>{`balance ${money(r.balance_minor, currency, false)}${off ? ' · does not add up' : ''}`}</span>
                    )}
                  </>
                )}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

const rows = (n: number) => `${n} ${n === 1 ? 'row' : 'rows'}`

const MAX_MARKS = 300

// One mark per row (a mark stands for a few rows when there are very many). Rows that do not add
// up stand tall and red. Bad rows are placed by their line in the file.
export function Strip({ rowCount, badLines, firstLine, label }: { rowCount: number; badLines: number[]; firstLine: number; label: string }) {
  const marks = Math.min(rowCount, MAX_MARKS)
  if (marks === 0) return null
  const per = rowCount / marks
  const bad = new Set<number>()
  for (const line of badLines) bad.add(Math.min(marks - 1, Math.floor(Math.min(Math.max(line - firstLine, 0), rowCount - 1) / per)))
  return (
    <div role="img" aria-label={label} className="flex h-6 items-end gap-px">
      {Array.from({ length: marks }, (_, i) => (
        <span key={i} className={clsx('min-w-px flex-1 rounded-mark', bad.has(i) ? 'h-6 bg-danger' : 'h-3 bg-ok')} />
      ))}
    </div>
  )
}

function Mark({ children, tone }: { children: ReactNode; tone: 'ok' | 'danger' | 'neutral' }) {
  return <span aria-hidden="true" className={clsx('mt-0.5 shrink-0', tone === 'ok' && 'text-ok', tone === 'danger' && 'text-danger', tone === 'neutral' && 'text-muted')}>{children}</span>
}
const icon = (d: string) => (
  <svg viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
)

// The proof that the columns are read right: the running balance moves from row to row by exactly
// the amount Njord read, or it does not.
export function Proof({ preview, fixes }: { preview: FormatPreview; fixes?: ReactNode }) {
  const check = preview.balance_check
  const dates = preview.dates
  const span = dates?.first && dates.last ? [dayMonthLong(dates.first), dayMonthLong(dates.last)] : null
  const firstLine = preview.rows[0]?.line ?? 2
  if (check.state === 'none') {
    return (
      <section aria-label="Proof" className="flex gap-2.5 rounded-control bg-surface-2 p-3.5">
        <Mark tone="neutral">{icon('M10 6v5M10 14v.01M10 2.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15z')}</Mark>
        <div>
          <p className="text-sm font-semibold text-ink">This file has no running balance</p>
          <p className="mt-0.5 text-small text-muted">So Njord cannot prove the reading. Check a few amounts against your bank before you save.</p>
        </div>
      </section>
    )
  }
  const ok = check.state === 'ok'
  return (
    <section aria-label="Proof" className={clsx('rounded-control p-3.5', ok ? 'bg-ok/10' : 'bg-danger/10')}>
      <div className="flex gap-2.5">
        <Mark tone={ok ? 'ok' : 'danger'}>{ok ? icon('M4 10.5l4 4 8-9') : icon('M10 6v5M10 14v.01M10 2.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15z')}</Mark>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink">{ok ? `Every balance adds up (${rows(check.checked)})` : `${check.bad === 1 ? '1 row does' : `${check.bad} rows do`} not add up: check the amount column`}</p>
          <p className="mt-0.5 text-small text-muted">
            {ok ? 'Each row’s amount moves the file’s own balance to the next one, so the columns are read right.' : 'Each marked row moves the file’s balance by a different amount from the one Njord read.'}
          </p>
          {fixes && <div className="mt-2 flex flex-wrap gap-2">{fixes}</div>}
        </div>
      </div>
      <div className="mt-3">
        <Strip rowCount={preview.row_count} badLines={ok ? [] : check.bad_lines} firstLine={firstLine} label={ok ? `${rows(preview.row_count)}, every balance adds up` : `${rows(preview.row_count)}, ${check.bad} ${check.bad === 1 ? 'does' : 'do'} not add up`} />
        <div className="mt-1 flex justify-between gap-2 text-label text-muted">
          <span>{span?.[0]}</span>
          <span>{ok ? 'Each mark is one row' : 'Tall red marks are the rows that do not add up'}</span>
          <span>{span?.[1]}</span>
        </div>
      </div>
    </section>
  )
}
