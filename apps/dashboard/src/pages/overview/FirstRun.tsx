import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import type { Member } from '../../types'

// The Overview before there are any accounts: four steps, the first one done when the
// household has its people, and the way in: Start with your statements. "Load the demo household" is left out: nothing in the browser loads it.
export function FirstRun({ members }: { members: Member[] }) {
  const steps = [
    { title: 'Add your household', detail: 'Who shares the money. Two people, or one, or more.', done: members.length > 0 },
    { title: 'Add your accounts', detail: 'Njord makes them from your statements. Property, pensions and loans are added by hand, with a balance.', done: false },
    { title: 'Drop your first statements', detail: 'PDFs and CSVs from your banks. Njord reads them and asks before saving anything.', done: false },
    { title: 'Close your first month', detail: 'Type the balances no file gives you, then see the month on one page.', done: false },
  ]
  const current = steps.findIndex((s) => !s.done)
  return (
    <section aria-labelledby="first-run" className="mx-auto max-w-xl py-6 medium:py-12">
      <h1 id="first-run" className="text-title font-semibold text-ink medium:text-[2rem]">
        Set up Njord
      </h1>
      <p className="mt-2 text-sm text-muted">Four steps to see where your household’s money is and where it goes. Everything stays on this computer.</p>
      <ol className="mt-6 space-y-2">
        {steps.map((s, i) => (
          <li key={s.title} aria-current={i === current ? 'step' : undefined} className={clsx('flex gap-3 rounded-control px-3 py-2.5', i === current && 'bg-surface shadow-tile')}>
            <span aria-hidden="true" className={clsx('mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-label font-bold', s.done ? 'bg-ok text-page' : i === current ? 'bg-ink text-page' : 'bg-surface-2 text-muted')}>
              {s.done ? '✓' : i + 1}
            </span>
            <span>
              <span className="block text-sm font-semibold text-ink">
                {s.title}
                {s.done && <span className="sr-only"> (done)</span>}
              </span>
              <span className="block text-small text-muted">{s.detail}</span>
            </span>
          </li>
        ))}
      </ol>
      <div className="mt-6 flex flex-wrap items-center gap-4">
        <RouterLink href="/start" className="inline-flex items-center rounded-control bg-accent px-3.5 py-2 text-sm font-semibold text-page hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          Start with your statements
        </RouterLink>
        <RouterLink href="/accounts?add=1" className="text-sm font-semibold text-ink underline hover:no-underline focus-visible:outline-2 focus-visible:outline-accent">
          Add an account by hand
        </RouterLink>
      </div>
    </section>
  )
}
