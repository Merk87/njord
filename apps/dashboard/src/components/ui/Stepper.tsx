import clsx from 'clsx'
import type { LinkComponent } from './nav'

export type StepState = 'done' | 'current' | 'todo'
export interface Step {
  id: string
  title: string
  detail: string
  state: StepState
}

const A: LinkComponent = ({ href, ...rest }) => <a href={href} {...rest} />

// The steps of a guided flow. Each step is a link (its address is `?step=`), so Back works.
// Vertical list on wider screens; "Step 2 of 4" with a progress bar on compact ones.
export function Stepper({
  label,
  steps,
  current,
  hrefFor,
  link: Link = A,
  compact,
}: {
  label: string
  steps: readonly Step[]
  current: string
  hrefFor: (id: string) => string
  link?: LinkComponent
  compact?: boolean
}) {
  const index = Math.max(0, steps.findIndex((s) => s.id === current))
  if (compact) {
    const step = steps[index]
    return (
      <div>
        <p className="text-sm text-muted">Step {index + 1} of {steps.length}</p>
        <div role="progressbar" aria-label={label} aria-valuemin={1} aria-valuemax={steps.length} aria-valuenow={index + 1} className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2">
          <div className="h-full rounded-full bg-accent" style={{ width: `${((index + 1) / steps.length) * 100}%` }} />
        </div>
        {step && <p className="mt-3 text-heading font-semibold text-ink">{step.title}</p>}
      </div>
    )
  }
  return (
    <nav aria-label={label}>
      <ol className="space-y-1">
        {steps.map((s, i) => {
          const on = s.id === steps[index]?.id
          return (
            <li key={s.id}>
              <Link
                href={hrefFor(s.id)}
                aria-current={on ? 'step' : undefined}
                className={clsx(
                  'flex gap-3 rounded-control px-3 py-2.5 focus-visible:outline-2 focus-visible:outline-accent',
                  on ? 'bg-surface shadow-tile' : 'hover:bg-surface-2',
                )}
              >
                <span
                  aria-hidden="true"
                  className={clsx(
                    'mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-label font-bold',
                    s.state === 'done' ? 'bg-ok text-page' : on ? 'bg-ink text-page' : 'bg-surface-2 text-muted',
                  )}
                >
                  {s.state === 'done' ? (
                    <svg viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                      <path d="m3.5 8.5 3 3 6-7" />
                    </svg>
                  ) : (
                    i + 1
                  )}
                </span>
                <span className="min-w-0">
                  <span className={clsx('block text-sm', on ? 'font-semibold text-ink' : 'text-ink')}>{s.title}</span>
                  {s.state === 'done' && <span className="sr-only">Done. </span>}
                  {s.detail && <span className="block text-[13px] text-muted">{s.detail}</span>}
                </span>
              </Link>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
