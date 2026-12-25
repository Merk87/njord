import clsx from 'clsx'
import { useMemo, useState, type ReactNode } from 'react'
import { FileCardList } from '../../components/imports/FileCardList'
import { cardsOf, tally } from '../../components/imports/fileCards'
import { UndoImport } from '../../components/imports/UndoImport'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, ErrorText } from '../../components/ui'
import { isDemo } from '../../demo/mode'
import { now } from '../../lib/clock'
import { isoDate } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { useSizeClass } from '../../lib/useUrlState'
import type { InboxTarget } from '../../types'
import { DropZone } from '../inbox/DropZone'
import { addedBy, addedByTarget, importLabel, plural, useStatements } from '../inbox/useStatements'

const READS = 'Njord reads Barclays, Revolut and Yonder on its own, and any bank’s CSV once you show it the columns.'
const SKIP = 'font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-accent'

function Step({ n, state, title, detail }: { n: number; state: 'done' | 'now' | 'todo'; title: string; detail: string }) {
  return (
    <li className="flex gap-3 text-sm">
      <span
        aria-hidden="true"
        className={clsx('grid size-6 shrink-0 place-items-center rounded-full text-label font-bold', state === 'done' ? 'bg-ok text-page' : state === 'now' ? 'bg-ink text-page' : 'bg-surface-2 text-muted')}
      >
        {state === 'done' ? '✓' : n}
      </span>
      <span>
        <span className="block font-semibold text-ink">
          {title}
          {state === 'done' && <span className="sr-only"> (done)</span>}
        </span>
        <span className="block text-small text-muted">{detail}</span>
      </span>
    </li>
  )
}

function Count({ n, label }: { n: number; label: string }) {
  return (
    <div className="rounded-control bg-surface-2 px-3 py-2">
      <span className="figure block text-title font-semibold text-ink">{n}</span>
      <span className="block text-small text-muted">{label}</span>
    </div>
  )
}

// The page after setup: drop every statement, answer what Njord cannot know, then import. It uses
// the Inbox's own file cards and its statements state (kept for the current month).
export default function StartPage() {
  const demo = isDemo()
  const compact = useSizeClass() === 'compact'
  const { reloadClose } = useHousehold()
  const month = useMemo(() => isoDate(now()).slice(0, 7), [])
  const s = useStatements(month, reloadClose)
  const [asking, setAsking] = useState<{ t: InboxTarget; file: string } | null>(null)

  const shown = s.preview?.files ?? []
  const cards = cardsOf(shown, s.picked, s.undone, s.unread)
  const counts = tally(cards)
  // An import was run and nothing added since is waiting to be answered or imported.
  const done = s.committed !== null && s.pickedFiles.length === 0 && counts.needYou === 0
  const reading = s.busy ? s.files.filter((f) => !shown.some((p) => p.name === f.name)).map((f) => f.name) : []
  const added = s.committed ? addedBy(s.committed, s.undone) : null
  const accountsIn = [...new Set(cards.filter((c) => c.state === 'imported').map((c) => c.entry.target?.account_name).filter((n): n is string => !!n))]
  const held = s.files.length
  // After an import, a file that was left waiting can still be answered and imported.
  const canImport = s.preview !== null && counts.needYou === 0 && s.pickedFiles.length > 0 && !s.busy

  const skip = (
    <RouterLink href="/" className={SKIP}>
      Skip for now
    </RouterLink>
  )

  const how = (
    <Card title="How it works">
      <ol className="space-y-3">
        <Step n={1} state={held > 0 ? 'done' : 'now'} title="Drop your statements" detail={held > 0 ? plural(held, 'file') + ' added' : 'All of them at once'} />
        <Step
          n={2}
          state={held === 0 ? 'todo' : counts.needYou > 0 ? 'now' : 'done'}
          title="Answer what Njord asks"
          detail={held === 0 ? 'Only what it cannot work out' : counts.needYou > 0 ? `${plural(counts.needYou, 'file')} ${counts.needYou === 1 ? 'needs' : 'need'} you` : 'All answered'}
        />
        <Step n={3} state={done ? 'done' : held > 0 && counts.needYou === 0 ? 'now' : 'todo'} title="Import" detail={done && added ? importLabel(added) : 'Payments, balances and accounts'} />
      </ol>
      {held > 0 && !done && (
        <div className="mt-4 grid grid-cols-3 gap-2">
          <Count n={counts.ready} label="ready" />
          <Count n={counts.needYou} label="need you" />
          <Count n={counts.leftOut} label="left out" />
        </div>
      )}
    </Card>
  )

  const byHand = (
    <Card title="No statements for an account?">
      <p className="text-sm text-muted">Property, pensions and loans without files are added by hand, with a balance.</p>
      <RouterLink href="/accounts" className="mt-3 inline-block text-sm font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-accent">
        Add it by hand
      </RouterLink>
    </Card>
  )

  const aside = (
    <aside aria-label="Other ways in" className="space-y-4">
      {how}
      {byHand}
      <p className="flex items-center justify-between gap-3 px-1 text-small text-muted">
        <span>You can do this later from the Inbox.</span>
        {!compact && skip}
      </p>
    </aside>
  )

  const actions = {
    assign: s.assignTo,
    remove: s.remove,
    pick: s.pick,
    chooseBank: s.chooseBank,
    reread: s.reread,
    keep: s.keepShown,
    created: () => {},
    undo: (t: InboxTarget, file: string) => setAsking({ t, file }),
  }

  let stand: ReactNode = null
  if (s.preview) {
    if (counts.needYou > 0) {
      stand = (
        <p role="status" className="text-sm text-ink">
          {counts.needYou === 1 ? 'Answer the file marked Needs you or New account to import.' : `Answer the ${counts.needYou} files marked Needs you or New account to import.`}
          {counts.leftOut > 0 && ' Files Njord cannot read are left out.'}
        </p>
      )
    } else if (!done && !canImport && !s.busy) {
      stand = <p className="text-sm text-muted">Nothing here can be imported yet. Add a statement, or look at the files left out.</p>
    }
  }

  return (
    <>
      <PageHeader
        title={done ? 'Your statements are in' : 'Start with your statements'}
        sentence={
          done
            ? 'Njord made your accounts and added the payments and balances from your files. Add more whenever you like.'
            : compact
              ? 'Add every statement you have. Njord works out the accounts and asks only what it cannot know.'
              : 'Drop every statement you have, for every account. Njord works out which account each one is, makes the accounts it has not seen, and asks only what it cannot know.'
        }
        actions={compact && skip}
      />
      <div className="grid grid-cols-12 gap-6">
        <div className="col-span-12 space-y-4 large:col-span-8">
          {demo ? (
            <Card title="Your statements">
              <p className="text-sm text-muted">The demo does not read files. In your own Njord you drop every statement you have here, and each one becomes a card that says what Njord will do with it or asks the one thing it cannot know.</p>
              <p className="mt-2 text-sm text-muted">{READS}</p>
            </Card>
          ) : (
            <>
              <DropZone
                onFiles={s.add}
                busy={s.busy}
                disabled={s.importing}
                compact={compact}
                tone={done ? 'quiet' : 'accent'}
                title={held > 0 ? 'Add more statements' : compact ? 'Add every statement you have' : 'Drop every statement you have'}
                hint={held > 0 || done ? 'Drop them here or choose files.' : compact ? 'PDFs and CSVs, for every account. Choose files.' : 'PDFs and CSVs, for every account, as many months as you like. Drop them here or choose files.'}
              />
              <p className="text-small text-muted">{READS}</p>
              {s.error && <ErrorText>{s.error}</ErrorText>}
              {(cards.length > 0 || reading.length > 0) && (
                <section aria-labelledby="your-files" className="space-y-3">
                  <h2 id="your-files" className="text-heading font-semibold text-ink">
                    Your files
                    <span className="ml-2 text-small font-normal text-muted">
                      {done
                        ? `${plural(cards.filter((c) => c.state === 'imported').length, 'file')} imported`
                        : counts.needYou > 0
                          ? `${plural(held, 'file')} · ${counts.needYou} need you`
                          : counts.leftOut === 0 && counts.ready === cards.length
                            ? `${plural(held, 'file')}, all ready`
                            : plural(held, 'file')}
                    </span>
                  </h2>
                  <fieldset disabled={s.importing} className="min-w-0">
                    <FileCardList cards={cards} reading={reading} files={s.files} variant="start" actions={actions} waiting={{ unread: s.unread, busy: s.busy }} />
                  </fieldset>
                  {done && added && (added.transactions > 0 || added.balances > 0) && (
                    <p role="status" className="text-sm text-ink">
                      {importLabel(added)} added{accountsIn.length > 0 && ` to ${accountsIn.length > 1 ? `${accountsIn.slice(0, -1).join(', ')} and ${accountsIn[accountsIn.length - 1]}` : accountsIn[0]}`}.
                    </p>
                  )}
                </section>
              )}
              <div className="flex flex-wrap items-center gap-3">
                {/* Stays while the import runs, so it can say so */}
                {(canImport || s.importing) && (
                  <Button variant="strong" disabled={s.busy} onClick={() => void s.commit()}>
                    {s.importing ? 'Importing…' : `Import ${plural(s.pickedFiles.length, 'file')}`}
                  </Button>
                )}
                {stand}
                {done && (
                  <RouterLink href="/" className="inline-flex items-center justify-center rounded-control bg-accent px-3.5 py-2 text-sm font-semibold text-page transition-colors duration-150 ease-corriente hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                    See your Overview
                  </RouterLink>
                )}
              </div>
            </>
          )}
        </div>
        <div className="col-span-12 large:col-span-4">{aside}</div>
      </div>
      {asking && typeof asking.t.result?.batch_id === 'number' && (
        <UndoImport
          batchId={asking.t.result.batch_id}
          {...addedByTarget(asking.t)}
          format={!!asking.t.summary.read_as}
          fileName={asking.file}
          detail={[asking.t.kind, asking.t.account_name].filter(Boolean).join(' · ')}
          onCancel={() => setAsking(null)}
          onDone={() => {
            s.markUndone(asking.t.result?.batch_id as number)
            reloadClose()
            setAsking(null)
          }}
          onAlreadyUndone={() => {
            s.markUndone(asking.t.result?.batch_id as number)
            setAsking(null)
          }}
        />
      )}
    </>
  )
}
