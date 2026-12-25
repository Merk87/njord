import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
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
import { forgetCloseDrafts, forgetStatements } from './store'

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

describe('Close the month: an account chosen from its balance', () => {
  const choices = [
    { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
    { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
  ]
  const key = 'dec.pdf::Revolut GBP'
  const why = 'Njord chose this because the file starts at the balance this account had reached.'
  const dec = { ...ready, key, kind: 'Revolut statement', account_id: 5, account_name: 'Sam Revolut', matched_by: 'balance', choices }
  const files = (...list: [string, object][]) => ({ files: list.map(([name, target]) => ({ name, error: null, targets: [target] })) })
  const toStep2 = async (preview: object, ...names: string[]) => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce(preview as never)
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), names.map(pdf))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    return screen.findByRole('region', { name: /Check what is new/ })
  }
  const importIt = async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [] })
    await userEvent.click(screen.getByRole('button', { name: /^Import \d/ }))
  }
  const sent = () => {
    const [path, , fields] = vi.mocked(api.uploadMany).mock.lastCall!
    expect(path).toBe('/inbox/commit')
    return JSON.parse((fields as { assignments: string }).assignments)
  }

  it('says why beside the target before Import, and offers another account', async () => {
    const check = await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    expect(within(check).getByText(why)).toBeInTheDocument()
    expect(within(check).getByRole('button', { name: 'Not this account?' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Import \d/ })).toBeEnabled()
  })

  it('imports into the account on screen', async () => {
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    await importIt()
    expect(sent()).toEqual({ [key]: 5 })
  })

  it('imports into the account chosen in step 2 after "Not this account?"', async () => {
    const check = await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    await userEvent.click(within(check).getByRole('button', { name: 'Not this account?' }))
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files(['dec.pdf', { ...dec, account_id: 4, account_name: 'Alex Revolut', matched_by: null }]) as never)
    await userEvent.selectOptions(within(check).getByLabelText(/Account for dec\.pdf/), '4')
    await within(check).findByText('Alex Revolut', { selector: 'p' })
    expect(within(check).queryByText(why)).not.toBeInTheDocument()
    await importIt()
    expect(sent()).toEqual({ [key]: 4 })
  })

  it('does not send the answer given for a file that was then unticked', async () => {
    const jan = { ...dec, key: 'jan.pdf::Revolut GBP', matched_by: null }
    const check = await toStep2(files(['dec.pdf', dec], ['jan.pdf', jan]), 'dec.pdf', 'jan.pdf')
    await userEvent.click(within(check).getByRole('button', { name: 'Not this account?' }))
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files(['dec.pdf', { ...dec, account_id: 4, account_name: 'Alex Revolut', matched_by: null }], ['jan.pdf', jan]) as never)
    await userEvent.selectOptions(within(check).getByLabelText(/Account for dec\.pdf/), '4')
    await within(check).findByText('Alex Revolut', { selector: 'p' })
    await userEvent.click(within(check).getByRole('checkbox', { name: 'Import dec.pdf' }))
    await importIt()
    expect(vi.mocked(api.uploadMany).mock.lastCall![1].map((f) => f.name)).toEqual(['jan.pdf'])
    expect(sent()).toEqual({})
  })

  it.each([null, 'format'])('adds nothing for a target matched by %s, or for a file that is not ticked', async (matchedBy) => {
    const other = { ...dec, key: 'other.pdf::x', matched_by: matchedBy }
    const unticked = { ...dec, key: 'jan.pdf::Revolut GBP' }
    const check = await toStep2(files(['other.pdf', other], ['jan.pdf', unticked]), 'other.pdf', 'jan.pdf')
    await userEvent.click(within(check).getByRole('checkbox', { name: 'Import jan.pdf' }))
    await importIt()
    expect(sent()).toEqual({})
  })
})

describe('Close the month: slow, failed and overlapping requests', () => {
  const choices = [
    { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
    { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
  ]
  const key = 'dec.pdf::Revolut GBP'
  const jan = 'jan.pdf::Revolut GBP'
  const dec = { ...ready, key, kind: 'Revolut statement', account_id: 4, account_name: 'Alex Revolut', matched_by: 'balance', choices }
  const sams = { ...dec, account_id: 5, account_name: 'Sam Revolut', matched_by: null }
  const asks = { ...dec, key: jan, account_id: null, account_name: null, matched_by: null, possible_account_ids: [4, 5], summary: {} }
  const files = (...list: [string, object][]) => ({ files: list.map(([name, target]) => ({ name, error: null, targets: [target] })) })
  const imported = { result: { status: 'imported', added: 38, message: '', batch_id: 21 } }
  const answers = (value: unknown) => vi.mocked(api.uploadMany).mockResolvedValueOnce(value as never)
  // A request that answers only when the test says so.
  const delayed = () => {
    let answer!: (v: unknown) => void
    vi.mocked(api.uploadMany).mockImplementationOnce(() => new Promise((ok) => { answer = ok }) as never)
    return (v: unknown) => act(async () => answer(v))
  }
  const region = () => screen.findByRole('region', { name: /Check what is new|What was imported/ })
  const toStep2 = async (preview: object, ...names: string[]) => {
    answers(preview)
    const page = renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), names.map(pdf))
    await userEvent.click(await screen.findByRole('button', { name: 'Check what is new' }))
    await region()
    return page
  }
  const chooseSam = async () => {
    await userEvent.click(screen.getByRole('button', { name: 'Not this account?' }))
    await userEvent.selectOptions(screen.getByLabelText(/Account for dec\.pdf/), '5')
  }
  const importButton = () => screen.getByRole('button', { name: /^Import(ing…| \d)/ })
  const sent = () => JSON.parse((vi.mocked(api.uploadMany).mock.lastCall![2] as { assignments: string }).assignments)
  const sentNames = () => vi.mocked(api.uploadMany).mock.lastCall![1].map((f) => f.name)

  it('keeps Import unavailable for a correction still out after leaving and coming back, then follows it', async () => {
    const first = await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    const correction = delayed()
    await chooseSam()
    first.unmount()
    renderAt(<CloseMonth />, '/inbox?step=2')
    await region()
    expect(importButton()).toBeDisabled()
    await correction(files(['dec.pdf', sams]))
    expect(screen.getByText('Sam Revolut', { selector: 'p' })).toBeInTheDocument()
    answers(files())
    await userEvent.click(importButton())
    expect(sent()).toEqual({ [key]: 5 })
  })

  it('keeps nothing of a read that answers after signing out', async () => {
    const read = delayed()
    const first = renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), pdf('dec.pdf'))
    first.unmount()
    forgetCloseDrafts() // what signing out does
    await read(files(['dec.pdf', dec]))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await screen.findByTestId('drop-zone')
    expect(screen.queryByText('dec.pdf')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: /Files added/ })).not.toBeInTheDocument()
  })

  it('leaves an unticked file unticked when another file is answered', async () => {
    await toStep2(files(['dec.pdf', dec], ['jan.pdf', asks]), 'dec.pdf', 'jan.pdf')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Import dec.pdf' }))
    answers(files(['dec.pdf', dec], ['jan.pdf', { ...sams, key: jan }]))
    await userEvent.click(screen.getByRole('button', { name: /^Use Sam Revolut/ }))
    expect(screen.getByRole('checkbox', { name: 'Import jan.pdf' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).not.toBeChecked()
    answers(files())
    await userEvent.click(importButton())
    expect(sentNames()).toEqual(['jan.pdf'])
  })

  it('blocks a file whose correction failed, until it is retried or the earlier account kept', async () => {
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    vi.mocked(api.uploadMany).mockRejectedValueOnce(new ApiError(500, 'boom'))
    await chooseSam()
    expect(await screen.findByText(/could not read this file again with Sam Revolut/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).not.toBeChecked()
    expect(importButton()).toBeDisabled()
    vi.mocked(api.uploadMany).mockRejectedValueOnce(new ApiError(500, 'boom'))
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(sent()).toEqual({ [key]: 5 })
    expect(importButton()).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Keep Alex Revolut' }))
    expect(screen.queryByText(/could not read this file again/)).not.toBeInTheDocument()
    answers(files())
    await userEvent.click(importButton())
    expect(sent()).toEqual({ [key]: 4 })
  })

  it('does not import a file removed while its correction was out, even if the next read fails', async () => {
    await toStep2(files(['dec.pdf', dec], ['jan.pdf', { ...dec, key: jan }]), 'dec.pdf', 'jan.pdf')
    delayed() // the correction never answers
    await userEvent.click(screen.getAllByRole('button', { name: 'Not this account?' })[0])
    await userEvent.selectOptions(screen.getByLabelText(/Account for dec\.pdf/), '5')
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    vi.mocked(api.uploadMany).mockRejectedValueOnce(new ApiError(500, 'boom'))
    await userEvent.click(await screen.findByRole('button', { name: 'Remove dec.pdf' }))
    expect(screen.queryByRole('article', { name: 'dec.pdf' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    await region()
    answers(files())
    await userEvent.click(importButton())
    expect(sentNames()).toEqual(['jan.pdf'])
  })

  it('keeps one part’s failed correction when the other part’s is given up', async () => {
    const usd = 'dec.pdf::Revolut USD'
    const both = { files: [{ name: 'dec.pdf', error: null, targets: [dec, { ...dec, key: usd }] }] }
    await toStep2(both, 'dec.pdf')
    delayed() // the first correction is overtaken by the second
    vi.mocked(api.uploadMany).mockRejectedValueOnce(new ApiError(500, 'boom'))
    for (const button of screen.getAllByRole('button', { name: 'Not this account?' })) await userEvent.click(button)
    const [gbpPick, usdPick] = screen.getAllByLabelText(/Account for dec\.pdf/)
    await userEvent.selectOptions(gbpPick, '5')
    await userEvent.selectOptions(usdPick, '5')
    expect(await screen.findAllByText(/could not read this file again/)).toHaveLength(2)
    await userEvent.click(screen.getAllByRole('button', { name: 'Keep Alex Revolut' })[0])
    expect(screen.getAllByText(/could not read this file again/)).toHaveLength(1)
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).toBeDisabled()
    expect(importButton()).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Keep Alex Revolut' }))
    answers(files())
    await userEvent.click(importButton())
    expect(sent()).toEqual({ [key]: 4, [usd]: 4 })
  })

  it('keeps an import and its Undo when more files are added, and does not upload it again', async () => {
    const sam = { ...sams, key: jan }
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    answers(files(['dec.pdf', { ...dec, ...imported }]))
    await userEvent.click(importButton())
    await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    answers(files(['jan.pdf', sam]))
    await userEvent.upload(screen.getByLabelText(/Statements/), pdf('jan.pdf'))
    expect(sentNames()).toEqual(['jan.pdf'])
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    await screen.findByRole('region', { name: /Check what is new/ })
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
    answers(files(['jan.pdf', { ...sam, result: { status: 'imported', added: 38, message: '', batch_id: 22 } }]))
    await userEvent.click(importButton())
    expect(sentNames()).toEqual(['jan.pdf'])
    await screen.findByRole('region', { name: /What was imported/ })
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Undo jan.pdf' })).toBeInTheDocument()
  })

  it('shows an imported file as imported in step 1, with no other account to send it to', async () => {
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    answers(files(['dec.pdf', { ...dec, ...imported }]))
    await userEvent.click(importButton())
    await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    const card = await screen.findByRole('article', { name: 'dec.pdf' })
    expect(within(card).getByText('Imported')).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Not this account?' })).not.toBeInTheDocument()
    expect(within(card).queryByText('Ready')).not.toBeInTheDocument()
  })

  it('refuses a new file with the name of an imported one until that import is undone', async () => {
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    answers(files(['dec.pdf', { ...dec, ...imported }]))
    await userEvent.click(importButton())
    await screen.findByRole('region', { name: /What was imported/ })
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    const why = 'dec.pdf is already imported. If this is a different file, rename it and add it again.'
    // On its own nothing is read; beside another file only the other one is.
    await userEvent.upload(screen.getByLabelText(/Statements/), pdf('dec.pdf'))
    expect(screen.getByText(why)).toBeInTheDocument()
    expect(api.uploadMany).toHaveBeenCalledTimes(2)
    answers(files(['jan.pdf', { ...sams, key: jan }]))
    await userEvent.upload(screen.getByLabelText(/Statements/), [pdf('dec.pdf'), pdf('jan.pdf')])
    expect(sentNames()).toEqual(['jan.pdf'])
    expect(screen.getByText(why)).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'dec.pdf' })).getByText('Imported')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 38, balances: 1 })
    await userEvent.click(await screen.findByRole('button', { name: 'Undo dec.pdf' }))
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Undo import' }))
    await screen.findByText('Import undone')
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    answers(files(['jan.pdf', { ...sams, key: jan }], ['dec.pdf', dec]))
    await userEvent.upload(screen.getByLabelText(/Statements/), pdf('dec.pdf'))
    expect(sentNames()).toEqual(['jan.pdf', 'dec.pdf'])
    expect(screen.queryByText(why)).not.toBeInTheDocument()
  })

  it('does not count the tick given for one account as approval for another', async () => {
    await toStep2(files(['dec.pdf', dec]), 'dec.pdf')
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).toBeChecked()
    answers(files(['dec.pdf', { ...sams, summary: overlap.summary }]))
    await chooseSam()
    expect(await screen.findByText(/same date and amount/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Import dec.pdf' })).not.toBeChecked()
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    const card = await screen.findByRole('article', { name: 'dec.pdf' })
    expect(within(card).getByText('Needs you')).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Import Sam Revolut anyway' })).toBeInTheDocument()
  })

  it('takes no answer while importing, then answers the waiting file and keeps the import and its Undo', async () => {
    await toStep2(files(['dec.pdf', dec], ['jan.pdf', asks]), 'dec.pdf', 'jan.pdf')
    const commit = delayed()
    await userEvent.click(importButton())
    expect(screen.getByRole('button', { name: /^Use Sam Revolut/ })).toBeDisabled()
    await commit(files(['dec.pdf', { ...dec, ...imported }]))
    answers(files(['jan.pdf', { ...sams, key: jan }]))
    await userEvent.click(screen.getByRole('button', { name: /^Use Sam Revolut/ }))
    expect(sentNames()).toEqual(['jan.pdf'])
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
    expect(screen.getByText('38 added')).toBeInTheDocument()
    answers(files(['jan.pdf', { ...sams, key: jan, result: { status: 'imported', added: 38, message: '', batch_id: 22 } }]))
    await userEvent.click(importButton())
    expect(sent()).toEqual({ [jan]: 5 })
    expect(sentNames()).toEqual(['jan.pdf'])
    expect(await screen.findByRole('button', { name: 'Undo jan.pdf' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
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
