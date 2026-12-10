import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture, overviewFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import CloseMonth from './CloseMonth'
import { forgetStatements } from './store'

const ready = {
  key: 'nov.pdf::20-00-00 12345678', kind: 'Northbank statement', file_account: '20-00-00 12345678', account_id: 1, account_name: 'Alex Current', choices: [],
  summary: { new: 38, duplicate: 2, error: 0, warnings: [], can_commit: true, detail: '2026-11-01 to 2026-11-30', period_start: '2026-11-01', period_end: '2026-11-30', end_minor: 187890, currency: 'GBP', matches: true, balances_new: 1 },
  error: null,
}
const unknown = { key: 'new.pdf::99-99-99 12344471', kind: 'Northbank statement', file_account: '99-99-99 12344471', account_id: null, account_name: null, choices: [{ id: 7, name: 'Alex Credit Card' }], summary: {}, error: null }
const dup = { ...ready, key: 'old.pdf::x', summary: { ...ready.summary, new: 0, duplicate: 20, balances_new: 0 } }
const overlap = { ...ready, key: 'csv::x', kind: 'Northbank CSV', summary: { ...ready.summary, new: 19, warnings: ['19 new rows have the same date and amount as transactions already imported from a different kind of file.'] } }
const pdf = (name: string) => new File(['%PDF-1.4'], name, { type: 'application/pdf' })
const dragged = (n: number) => ({ types: ['Files'], items: Array.from({ length: n }, () => ({ kind: 'file' })), files: Array.from({ length: n }, (_, i) => pdf(`f${i}.pdf`)) })

const status = {
  month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null,
  accounts: [
    { account_id: 1, name: 'Alex Current', has_balance: false, needs_statement: true, has_statement: false },
    { account_id: 2, name: 'Sam Current', has_balance: false, needs_statement: true, has_statement: false },
  ],
  balances_missing: 2, statements_missing: 2, payees_need_category: 3, done: 4, total: 7,
}
const checkin = [
  { account_id: 4, name: 'Alex Pension', institution: 'Lumen', type: 'pension', kind: 'asset', currency: 'GBP', last_minor: 9_709_054, last_as_of: '2026-10-31', last_source: 'manual', recorded_for_date: false },
  { account_id: 5, name: 'Family Home', institution: 'Valuation', type: 'property', kind: 'asset', currency: 'GBP', last_minor: 40_333_496, last_as_of: '2026-10-31', last_source: 'manual', recorded_for_date: false },
  { account_id: 6, name: 'Joint Savings', institution: 'Harbour', type: 'savings', kind: 'asset', currency: 'GBP', last_minor: 100, last_as_of: '2026-11-30', last_source: 'manual', recorded_for_date: true },
]

let handlers: Record<string, (path: string) => unknown>
beforeEach(() => {
  vi.clearAllMocks()
  forgetStatements()
  localStorage.clear()
  sessionStorage.clear()
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => status,
    '/checkin': () => checkin,
    '/reports/overview': (p) => ({
      ...overviewFixture, as_of: '2026-11-30',
      kpis: { ...overviewFixture.kpis, net_worth: 49_407_900, change_vs_previous_month: p.includes('member') ? 32_800 : 116_800 },
      changes_by_type: [{ type: 'current', kind: 'asset', change_minor: -364_100 }, { type: 'savings', kind: 'asset', change_minor: 78_100 }, { type: 'mortgage', kind: 'liability', change_minor: -90_000 }],
    }),
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
})
afterEach(() => vi.unstubAllGlobals())

describe('Close the month: steps', () => {
  it('titles the month, lists the four steps as links, and keeps the step in the address', async () => {
    const page = renderAt(<CloseMonth />, '/inbox')
    expect(await screen.findByRole('heading', { name: 'Close November', level: 1 })).toBeInTheDocument()
    const steps = screen.getByRole('navigation', { name: 'Close November' })
    const links = within(steps).getAllByRole('link')
    expect(links.map((l) => l.getAttribute('href'))).toEqual(['/inbox?month=2026-11&step=1', '/inbox?month=2026-11&step=2', '/inbox?month=2026-11&step=3', '/inbox?month=2026-11&step=4'])
    expect(links[0]).toHaveAttribute('aria-current', 'step')
    await userEvent.click(links[2])
    expect(page.params().get('step')).toBe('3')
    expect(await screen.findByRole('region', { name: /Type the balances no file gives you/ })).toBeInTheDocument()
  })

  it('resumes the same month at the step it was left on', async () => {
    const first = renderAt(<CloseMonth />, '/inbox?step=3')
    await screen.findByRole('region', { name: /Type the balances/ })
    first.unmount()
    renderAt(<CloseMonth />, '/inbox')
    expect(await screen.findByRole('region', { name: /Type the balances/ })).toBeInTheDocument()
  })

  // The Inbox count includes them, so every step says where they are, not only right after an import.
  it.each(['1', '3', '4'])('says on step %s how many payees need a category, with a link to name them', async (step) => {
    renderAt(<CloseMonth />, `/inbox?step=${step}`)
    expect(await screen.findByText(/3 payees need a category/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Name them' })).toHaveAttribute('href', '/transactions?needs=category')
  })

  it('says nothing about payees when every payee has a category', async () => {
    handlers['/close/status'] = () => ({ ...status, payees_need_category: 0 })
    renderAt(<CloseMonth />, '/inbox?step=3')
    await screen.findByRole('region', { name: /Type the balances/ })
    expect(screen.queryByText(/need a category/)).not.toBeInTheDocument()
  })

  it('shows "Step 2 of 4" and a progress bar on a phone, with Back and the next step below', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    renderAt(<CloseMonth />, '/inbox?step=2')
    expect(await screen.findByText('Step 2 of 4')).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Close November' })).toHaveAttribute('aria-valuenow', '2')
    expect(screen.getByRole('button', { name: 'Back' })).toBeInTheDocument()
  })
})

describe('Close the month: statements (moved from Inbox)', () => {
  it('shows a ready state while files are held over the drop zone, and goes back when they leave', async () => {
    renderAt(<CloseMonth />, '/inbox?step=1')
    const zone = await screen.findByTestId('drop-zone')
    fireEvent.dragEnter(zone, { dataTransfer: dragged(3) })
    expect(zone).toHaveAttribute('data-dragging', 'true')
    expect(within(zone).getByText('Release to add 3 files')).toBeInTheDocument()
    fireEvent.dragLeave(zone, { dataTransfer: dragged(3) })
    expect(zone).toHaveAttribute('data-dragging', 'false')
  })

  it('does not flicker when the pointer crosses the zone’s own children, and ignores what is not a file', async () => {
    renderAt(<CloseMonth />, '/inbox?step=1')
    const zone = await screen.findByTestId('drop-zone')
    const inner = zone.querySelector('input')!
    fireEvent.dragEnter(zone, { dataTransfer: dragged(1) })
    fireEvent.dragEnter(inner, { dataTransfer: dragged(1) })
    fireEvent.dragLeave(zone, { dataTransfer: dragged(1) })
    expect(zone).toHaveAttribute('data-dragging', 'true')
    fireEvent.dragLeave(inner, { dataTransfer: dragged(1) })
    expect(zone).toHaveAttribute('data-dragging', 'false')
    fireEvent.dragEnter(zone, { dataTransfer: { types: ['text/plain'], items: [{}], files: [] } })
    expect(zone).toHaveAttribute('data-dragging', 'false')
  })

  it('keeps a file dropped beside the zone from replacing the page', async () => {
    renderAt(<CloseMonth />, '/inbox?step=1')
    await screen.findByTestId('drop-zone')
    const event = new Event('drop', { cancelable: true }) as Event & { dataTransfer?: unknown }
    event.dataTransfer = dragged(1)
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
  })

  it('works out which account each file is, and says which statements are not here yet', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    const list = await screen.findByRole('region', { name: /Files added/ })
    expect(list).toHaveTextContent('Alex Current')
    // The card: the bank's kind of statement, the period, what is new, and the file name.
    expect(list).toHaveTextContent('Northbank statement')
    expect(list).toHaveTextContent('1 to 30 Nov')
    expect(list).toHaveTextContent('38 new, 2 already in')
    expect(list).toHaveTextContent('nov.pdf')
    expect(within(list).getByText('Ready')).toBeInTheDocument()
    expect(screen.getByText(/Not here yet:/)).toHaveTextContent('Not here yet: Sam Current.')
    expect(api.post).not.toHaveBeenCalled()
  })

  it('shows what each file adds and imports the ready ones in one step, with the count in the button', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }, { name: 'old.pdf', error: null, targets: [dup] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '' } }] }] })
    const page = renderAt(<CloseMonth />, '/inbox?step=1')
    const nov = pdf('nov.pdf')
    await userEvent.upload(await screen.findByLabelText(/Statements/), [nov, pdf('old.pdf')])
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    expect(page.params().get('step')).toBe('2')
    const check = await screen.findByRole('region', { name: /Check what is new/ })
    expect(check).toHaveTextContent('Ends at £1,878.90, matches the statement')
    expect(check).toHaveTextContent('38 new, 1 balance, 2 already in')
    expect(check).toHaveTextContent('Nothing new: already in')
    expect(within(check).getByText('Ready')).toBeInTheDocument()
    expect(screen.getByText(/Still missing:/).parentElement).toHaveTextContent('Sam Current. Add its statement or type its balance in the next step.')
    await userEvent.click(screen.getByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', [nov], { assignments: '{}' }))
    expect(await screen.findByText('38 transactions and 1 balance imported.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Name them' })).toHaveAttribute('href', '/transactions?needs=category')
    expect(screen.getByText(/3 payees need a category/)).toBeInTheDocument()
  })

  it('says it is importing, and cannot be pressed again, while the import is under way', async () => {
    let finish!: (v: unknown) => void
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockImplementationOnce(() => new Promise((r) => (finish = r)))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), [pdf('nov.pdf')])
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    expect(await screen.findByRole('button', { name: 'Importing…' })).toBeDisabled()
    finish({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '' } }] }] })
    expect(await screen.findByText('38 transactions and 1 balance imported.')).toBeInTheDocument()
  })

  it('offers Undo right after an import, and says so once it is undone', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '', batch_id: 21 } }] }] })
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 38, balances: 1 })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    expect(done).toHaveTextContent('38 added')
    expect(screen.getByText('38 transactions and 1 balance imported.')).toBeInTheDocument()
    await userEvent.click(within(done).getByRole('button', { name: /^Undo/ }))
    const dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('The 38 payments and 1 balance it added are removed.')
    expect(dialog).toHaveTextContent('nov.pdf')
    expect(dialog).toHaveTextContent('Alex Current')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Undo import' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/imports/21'))
    expect(await within(done).findByText('Import undone')).toBeInTheDocument()
    expect(within(done).queryByRole('button', { name: /^Undo/ })).not.toBeInTheDocument()
    expect(within(done).getByText('Undone')).toBeInTheDocument()
    expect(within(done).queryByText('Imported')).not.toBeInTheDocument()
    expect(screen.queryByText('38 transactions and 1 balance imported.')).not.toBeInTheDocument()
  })

  it('shows an import as undone when the server says it already was', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '', batch_id: 21 } }] }] })
    vi.mocked(api.delete).mockRejectedValueOnce(new ApiError(409, 'This import was already undone'))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(within(done).getByRole('button', { name: /^Undo/ }))
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Undo import' }))
    expect(await within(done).findByText('Import undone')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(within(done).getByText('Undone')).toBeInTheDocument()
    expect(within(done).queryByRole('button', { name: /^Undo/ })).not.toBeInTheDocument()
  })

  it('keeps an undone import undone when you leave the month and come back', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '', batch_id: 21 } }] }] })
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 38, balances: 1 })
    const first = renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(within(done).getByRole('button', { name: /^Undo/ }))
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Undo import' }))
    await within(done).findByText('Import undone')
    first.unmount()
    renderAt(<CloseMonth />, '/inbox?step=2')
    const again = await screen.findByRole('region', { name: /What was imported/ })
    expect(within(again).getByText('Import undone')).toBeInTheDocument()
    expect(within(again).queryByRole('button', { name: /^Undo/ })).not.toBeInTheDocument()
  })

  it('offers no Undo when the import has no batch, and Cancel leaves the import as it was', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '', batch_id: null } }] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    expect(within(done).queryByRole('button', { name: /^Undo/ })).not.toBeInTheDocument()
  })

  it('Cancel leaves an Inbox import as it was', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [{ ...ready, result: { status: 'imported', added: 38, message: '', batch_id: 21 } }] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 38 transactions and 1 balance' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(within(done).getByRole('button', { name: /^Undo/ }))
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(api.delete).not.toHaveBeenCalled()
    expect(within(done).getByRole('button', { name: /^Undo/ })).toBeInTheDocument()
    expect(within(done).getByText('Imported')).toBeInTheDocument()
  })

  it('asks which account an unknown statement is and previews again with the answer', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'new.pdf', error: null, targets: [unknown] }] })
      .mockResolvedValueOnce({ files: [{ name: 'new.pdf', error: null, targets: [{ ...unknown, account_id: 7, account_name: 'Alex Credit Card', summary: ready.summary }] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('new.pdf'))
    expect(await screen.findByText('Which account is this?')).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText(/Account for new\.pdf/), '7')
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ 'new.pdf::99-99-99 12344471': 7 }) }))
    expect(await screen.findByText('Alex Credit Card')).toBeInTheDocument()
  })

  it('shows a balance note quietly and still ticks the file, and says in a sentence why it was not imported', async () => {
    const note = 'Njord will not record balances from this file: this file has no balance column.'
    const kite = { ...ready, key: 'kite.csv::', kind: 'Kite CSV', summary: { new: 6, duplicate: 0, error: 0, warnings: [], can_commit: true, detail: '', balances_new: 0, read_as: 'Kite', balance_note: note } }
    const why = 'a different value (manual) is already recorded for 2026-11-30; delete it first to correct it'
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'kite.csv', error: null, targets: [kite] }] })
      .mockResolvedValueOnce({ files: [{ name: 'kite.csv', error: null, targets: [{ ...kite, result: { status: 'blocked', added: 0, message: why, batch_id: null, balances: 0, balances_recorded: false } }] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('kite.csv'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    const check = await screen.findByRole('region', { name: /Check what is new/ })
    expect(within(check).getByText(note)).toHaveClass('text-muted')
    expect(screen.getByRole('checkbox', { name: 'Import kite.csv' })).toBeChecked()
    await userEvent.click(screen.getByRole('button', { name: 'Import 6 transactions' }))
    const done = await screen.findByRole('region', { name: /What was imported/ })
    expect(within(done).getByText('A different value (manual) is already recorded for 2026-11-30; delete it first to correct it')).toBeInTheDocument()
    expect(done).not.toHaveTextContent(/blocked/)
  })

  it('does not tick a file that looks like a copy of what is already there', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: 'nov.csv', error: null, targets: [overlap] }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.csv'))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    expect(await screen.findByText(/same date and amount/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Import nov.csv' })).not.toBeChecked()
    expect(screen.getByRole('button', { name: /^Import 0 transactions/ })).toBeDisabled()
  })

  it('shows a file that could not be read without stopping the others, and a server failure', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: 'bad.pdf', error: 'this PDF is not a statement Njord knows', targets: [] }, { name: 'nov.pdf', error: null, targets: [ready] }] })
      .mockRejectedValueOnce(new ApiError(500, 'boom'))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), [pdf('bad.pdf'), pdf('nov.pdf')])
    expect(await screen.findByText(/not a statement Njord knows/)).toBeInTheDocument()
    expect(screen.getByText('Alex Current')).toBeInTheDocument()
    await userEvent.upload(screen.getByLabelText(/Statements/), pdf('x.pdf'))
    expect(await screen.findByText('boom')).toBeInTheDocument()
  })

  it('keeps the files when you leave the month and come back in this session', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: 'nov.pdf', error: null, targets: [ready] }] })
    const first = renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('nov.pdf'))
    await screen.findByRole('region', { name: /Files added/ })
    first.unmount()
    renderAt(<CloseMonth />, '/inbox?step=1')
    expect(await screen.findByRole('region', { name: /Files added/ })).toHaveTextContent('nov.pdf')
  })
})

describe('Close the month: typing the rest (moved from Check-in)', () => {
  it('lists only the accounts without a month-end balance, with last month’s value', async () => {
    renderAt(<CloseMonth />, '/inbox?step=3')
    const step = await screen.findByRole('region', { name: /Type the balances/ })
    expect(await within(step).findByText('October £97,090.54')).toBeInTheDocument()
    expect(within(step).queryByText('Joint Savings')).not.toBeInTheDocument()
    expect(step).toHaveTextContent('Blank rows are skipped. Debts are typed as what you owe.')
    expect(api.get).toHaveBeenCalledWith('/checkin?as_of=2026-11-30')
  })

  it('saves only the rows that were filled, and nothing before Save', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ saved: 1, unchanged: 0 })
    renderAt(<CloseMonth />, '/inbox?step=3')
    const field = await screen.findByLabelText('Balance for Alex Pension')
    expect(screen.getByRole('button', { name: 'Save 0 balances' })).toBeDisabled()
    await userEvent.type(field, '96,242.43')
    expect(api.post).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Save 1 balance' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/checkin', { as_of: '2026-11-30', entries: [{ account_id: 4, amount: '96,242.43' }] }))
    expect(await screen.findByText('Saved 1 balance.')).toBeInTheDocument()
  })

  it('fills the blanks with last month’s values on request', async () => {
    renderAt(<CloseMonth />, '/inbox?step=3')
    await userEvent.type(await screen.findByLabelText('Balance for Alex Pension'), '1')
    await userEvent.click(screen.getByRole('button', { name: 'Same as October for the rest' }))
    expect(screen.getByLabelText('Balance for Family Home')).toHaveValue('403334.96')
    expect(screen.getByLabelText('Balance for Alex Pension')).toHaveValue('1')
  })

  it('keeps typed balances on this device for the month until they are saved', async () => {
    const first = renderAt(<CloseMonth />, '/inbox?step=3')
    await userEvent.type(await screen.findByLabelText('Balance for Alex Pension'), '12.5')
    first.unmount()
    renderAt(<CloseMonth />, '/inbox?step=3')
    expect(await screen.findByLabelText('Balance for Alex Pension')).toHaveValue('12.5')
  })

  it('drops a letter as it is typed, and shows the server’s message', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'a different value (manual) is already recorded'))
    renderAt(<CloseMonth />, '/inbox?step=3')
    const field = await screen.findByLabelText('Balance for Family Home')
    await userEvent.type(field, '12.34a')
    expect(field).toHaveValue('12.34')
    await userEvent.click(screen.getByRole('button', { name: 'Save 1 balance' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/already recorded/)
  })

  it('keeps a third decimal as typed, says why it cannot be saved, and sends nothing', async () => {
    renderAt(<CloseMonth />, '/inbox?step=3')
    const field = await screen.findByLabelText('Balance for Family Home')
    await userEvent.type(field, '1.500')
    expect(field).toHaveValue('1.500')
    await userEvent.click(screen.getByRole('button', { name: 'Save 1 balance' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('GBP amounts have at most 2 decimals')
    expect(api.post).not.toHaveBeenCalled()
  })
})

describe('Close the month: the month in one line', () => {
  it('says whether the household is better off, by person, and what moved it', async () => {
    renderAt(<CloseMonth />, '/inbox?step=4')
    const line = await screen.findByRole('region', { name: 'November in one line' })
    await waitFor(() => expect(line).toHaveTextContent('+£1,168. The household is better off than at the end of October. Net worth is £494,079.'))
    const people = await within(line).findByRole('list', { name: 'By person' })
    await waitFor(() => expect(people).toHaveTextContent('Alex+£328'))
    const moved = await screen.findByRole('region', { name: 'What moved it' })
    expect(moved).toHaveTextContent('Current accounts−£3,641')
    expect(moved).toHaveTextContent('Current accounts fell £3,641.')
    expect(within(moved).getByRole('link', { name: 'See where it went' })).toHaveAttribute('href', '/flow?end=2026-11-30')
  })

  it('leaves out an account type whose change is not known instead of failing', async () => {
    const overview = handlers['/reports/overview']
    handlers['/reports/overview'] = (p) => ({ ...(overview(p) as object), changes_by_type: [{ type: 'pension', kind: 'asset', change_minor: null }, { type: 'savings', kind: 'asset', change_minor: 78_100 }] })
    renderAt(<CloseMonth />, '/inbox?step=4')
    const moved = await screen.findByRole('region', { name: 'What moved it' })
    expect(moved).toHaveTextContent('Savings+£781')
    expect(moved).not.toHaveTextContent('Pension')
  })

  it('closes the month and says so', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ ...status, closed: true })
    renderAt(<CloseMonth />, '/inbox?step=4')
    await userEvent.click(await screen.findByRole('button', { name: 'Close November' }))
    expect(api.post).toHaveBeenCalledWith('/close', { month: '2026-11' })
    expect(await screen.findByText('November closed.')).toBeInTheDocument()
  })

  it('works on an earlier month from its address', async () => {
    handlers['/close/status'] = (p) => ({ ...status, month: p.includes('month=2026-10') ? '2026-10' : '2026-11', closed: p.includes('month=2026-10'), closed_at: '2026-11-03T10:00:00' })
    renderAt(<CloseMonth />, '/inbox?month=2026-10&step=4')
    expect(await screen.findByRole('heading', { name: 'Close October', level: 1 })).toBeInTheDocument()
    expect(await screen.findByText('October was closed on 3 November.')).toBeInTheDocument()
  })
})
