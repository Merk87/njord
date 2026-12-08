import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Skeleton, Stepper, type Step } from '../../components/ui'
import { monthEnd, monthName } from '../../lib/dates'
import { useCloseStatus, useHousehold } from '../../lib/household'
import { useQueryState, useSizeClass } from '../../lib/useUrlState'
import { StepBalances } from './StepBalances'
import { StepMonth } from './StepMonth'
import { StepAdd, StepCheck } from './StepStatements'
import { loadStep, saveStep } from './store'
import { addedBy, importLabel, plural, totals, useStatements } from './useStatements'

export const STEPS = ['1', '2', '3', '4'] as const
const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/

// Close the month: the month-end routine in one guided flow. Nothing is saved until
// Import (step 2) or Save (step 3). ?month=YYYY-MM&step=1..4
export default function CloseMonth() {
  const { get, set } = useQueryState()
  const navigate = useNavigate()
  const compact = useSizeClass() === 'compact'
  const { members, reloadClose } = useHousehold()
  const asked = get('month')
  const monthParam = asked && MONTH.test(asked) ? asked : null
  const status = useCloseStatus(monthParam ?? undefined)
  const month = monthParam ?? status.data?.month ?? null
  const stepParam = get('step')
  const step = stepParam && (STEPS as readonly string[]).includes(stepParam) ? stepParam : (month && loadStep(month)) || '1'
  useEffect(() => {
    if (month) saveStep(month, step)
  }, [month, step])

  const refresh = () => {
    status.reload()
    reloadClose()
  }
  const s = useStatements(month ?? '', refresh)
  const [undone, setUndone] = useState<number[]>([]) // imports undone from step 2, by batch
  const st = status.data && status.data.month === month ? status.data : null
  const name = month ? monthName(`${month}-01`) : ''
  const go = (to: string) => set({ step: to === '1' ? '1' : to })

  if (!month) {
    return (
      <>
        <PageHeader title="Close the month" />
        <Skeleton className="h-64" />
      </>
    )
  }

  const added = s.committed ? addedBy(s.committed, undone) : null
  const found = totals(s.preview?.files ?? [])
  const steps: Step[] = [
    {
      id: '1',
      title: 'Add statements',
      detail: s.files.length ? `${plural(s.files.length, 'file')} added` : st && st.statements_missing === 0 ? 'Every statement is in' : 'PDFs and CSVs',
      state: s.files.length > 0 || (st?.statements_missing === 0 && !s.preview) ? 'done' : step === '1' ? 'current' : 'todo',
    },
    {
      id: '2',
      title: 'Check what is new',
      detail: added ? `${importLabel(added)} imported` : s.preview ? `${importLabel(found)} found` : 'What each file adds',
      state: s.committed || (st?.statements_missing === 0 && !s.preview) ? 'done' : step === '2' ? 'current' : 'todo',
    },
    {
      id: '3',
      title: 'Type the rest',
      detail: st ? (st.balances_missing === 0 ? 'Every balance is in' : `${plural(st.balances_missing, 'balance')} to type`) : 'Balances no file gives you',
      state: st?.balances_missing === 0 ? 'done' : step === '3' ? 'current' : 'todo',
    },
    { id: '4', title: `See ${name}`, detail: 'Net worth and what moved it', state: st?.closed ? 'done' : step === '4' ? 'current' : 'todo' },
  ].map((x) => (x.id === step && x.state !== 'done' ? { ...x, state: 'current' as const } : x)) as Step[]

  const next: Record<string, { label: string; to: string } | null> = {
    '1': { label: s.preview ? 'Check what is new' : st?.statements_missing === 0 ? 'Next' : 'Skip to typing balances', to: s.preview ? '2' : '3' },
    '2': { label: 'Type the rest', to: '3' },
    '3': { label: `See ${name}`, to: '4' },
    '4': null,
  }
  const nextStep = next[step]
  const payees = st?.payees_need_category ?? 0

  const body = (
    <>
      {step === '1' && <StepAdd s={s} status={st} compact={compact} onImported={refresh} />}
      {step === '2' && (
        <>
          <StepCheck
            s={s}
            status={st}
            undone={undone}
            onUndone={(id) => {
              setUndone((u) => [...u, id])
              refresh() // the month's counts changed
            }}
          />
          {s.committed && added && (added.transactions > 0 || added.balances > 0) && (
            <p role="status" className="mt-3 text-sm text-ok">
              {importLabel(added)} imported.
            </p>
          )}
          {s.committed && payees > 0 && (
            <p className="mt-3 text-sm text-ink">
              {plural(payees, 'payee')} {payees === 1 ? 'needs' : 'need'} a category.{' '}
              <RouterLink href="/transactions?needs=category" className="font-semibold text-accent hover:underline">
                Name them
              </RouterLink>
            </p>
          )}
        </>
      )}
      {step === '3' && <StepBalances month={month} monthEnd={monthEnd(month)} onSaved={refresh} />}
      {step === '4' && <StepMonth month={month} status={st} members={members} onClosed={refresh} />}
    </>
  )

  const footer = (
    <div className={compact ? 'sticky bottom-[calc(4rem+env(safe-area-inset-bottom))] z-20 -mx-4 mt-4 flex justify-between gap-2 border-t border-line bg-page/95 px-4 py-3' : 'mt-4 flex justify-end gap-2'}>
      {step !== '1' ? (
        <Button variant="ghost" onClick={() => go(String(Number(step) - 1))}>
          Back
        </Button>
      ) : (
        <span />
      )}
      {nextStep && (step !== '2' || s.committed || !s.preview) && (
        <Button variant={step === '2' && !s.committed ? 'ghost' : 'primary'} onClick={() => go(nextStep.to)}>
          {nextStep.label}
        </Button>
      )}
    </div>
  )

  return (
    <>
      <PageHeader
        title={`Close ${name}`}
        sentence={compact ? undefined : 'Everything for the month in one place. Nothing is saved until you press Import.'}
        actions={
          !compact && (
            <Button variant="ghost" onClick={() => navigate('/')}>
              Save and finish later
            </Button>
          )
        }
      />
      {compact ? (
        <>
          <Stepper label={`Close ${name}`} steps={steps} current={step} hrefFor={(id) => `?month=${month}&step=${id}`} link={RouterLink} compact />
          <div className="mt-4">{body}</div>
          {footer}
        </>
      ) : (
        <div className="grid grid-cols-12 gap-6">
          <div className="col-span-12 expanded:col-span-4 large:col-span-3">
            <Stepper label={`Close ${name}`} steps={steps} current={step} hrefFor={(id) => `?month=${month}&step=${id}`} link={RouterLink} />
          </div>
          <div className="col-span-12 expanded:col-span-8 large:col-span-9">
            {body}
            {footer}
          </div>
        </div>
      )}
    </>
  )
}
