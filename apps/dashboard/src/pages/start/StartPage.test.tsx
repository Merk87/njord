import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
vi.mock('../../demo/mode', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../demo/mode')>()
  return { ...actual, isDemo: vi.fn(() => false) }
})
import { api } from '../../api/client'
import { isDemo } from '../../demo/mode'
import { forgetStatements } from '../inbox/store'
import type { FormatPreview, ImportMapping, InboxFile, InboxTarget } from '../../types'
import StartPage from './StartPage'

const choices = [
  { id: 3, name: 'Joint Bills', institution: 'Northbank', owners: [1, 2], last4: '2290' },
  { id: 7, name: 'Alex Current', institution: 'Northbank', owners: [1], last4: '4471' },
]
const summary = { new: 84, duplicate: 3, error: 0, warnings: [], can_commit: true, period_start: '2026-11-01', period_end: '2026-11-30', end_minor: 234018, currency: 'GBP', matches: true, balances_new: 1 }
const target = (extra: Partial<InboxTarget> = {}): InboxTarget => ({
  key: 'nov.pdf::1', kind: 'Northbank statement', file_account: '20-00-00 12345678', account_id: 3, account_name: 'Joint Bills', choices, summary, error: null, ...extra,
})
const file = (name: string, extra: Partial<InboxFile> = {}): InboxFile => ({ name, error: null, targets: [target({ key: `${name}::1` })], ...extra })
const newAccount = (name: string) =>
  file(name, {
    targets: [
      target({
        key: `${name}::5678`, account_id: null, account_name: null, summary: { ...summary, new: 41 },
        proposal: { institution: 'Northbank', type: 'current', currency: 'GBP', name: 'Northbank ••5678', ref: '20-00-00 12345678' },
      }),
    ],
  })
const mapping: ImportMapping = {
  date: 'Date', date_order: 'dmy', description: ['Description'], amount: { signed: 'Amount', flip: false },
  decimal: '.', balance: null, account: null, category: null, currency: 'GBP', balance_owed: false,
}
const unknownCsv = (name: string, banks: { id: number; bank: string }[] = []) =>
  file(name, { targets: [], format_needed: { header: ['Date', 'Description', 'Amount'], mapping, check: [], unplaced: [], banks } })
const unreadable = (name: string) => file(name, { error: 'this PDF is not a statement Njord knows', targets: [] })

const upload = (name: string, type = 'application/pdf') => new File(['x'], name, { type })
const answers: Record<string, unknown> = { '/meta': metaFixture, '/members': membersFixture, '/accounts': [], '/close/status': { month: '2026-12', month_end: '2026-12-31', closed: false, closed_at: null, accounts: [], balances_missing: 0, statements_missing: 0, payees_need_category: 0, done: 0, total: 0 } }
const read = (...files: InboxFile[]) => vi.mocked(api.uploadMany).mockResolvedValueOnce({ files })
const drop = async (...files: File[]) => userEvent.upload(await screen.findByLabelText(/Statements/), files)

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(isDemo).mockReturnValue(false)
  forgetStatements()
  vi.mocked(api.get).mockImplementation(async (path: string) => answers[path.split('?')[0]] as never)
})
afterEach(() => vi.unstubAllGlobals())

describe('Start with your statements', () => {
  it('opens with what to do, the banks Njord reads, and the ways out', async () => {
    renderAt(<StartPage />, '/start')
    expect(await screen.findByRole('heading', { name: 'Start with your statements', level: 1 })).toBeInTheDocument()
    expect(screen.getByText('Njord reads Barclays, Revolut and Yonder on its own, and any bank’s CSV once you show it the columns.')).toBeInTheDocument()
    expect(screen.getByText('Drop every statement you have')).toBeInTheDocument()
    const how = screen.getByRole('region', { name: 'How it works' })
    expect(within(how).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      expect.stringContaining('Drop your statements'),
      expect.stringContaining('Answer what Njord asks'),
      expect.stringContaining('Import'),
    ])
    expect(screen.getByRole('link', { name: 'Add it by hand' })).toHaveAttribute('href', '/accounts')
    expect(screen.getByRole('link', { name: 'Skip for now' })).toHaveAttribute('href', '/')
    expect(screen.getByText('You can do this later from the Inbox.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
  })

  it('puts the files in cards and says what stands in the way until every card is ready', async () => {
    read(file('nov.pdf'), newAccount('Statement_5678_Nov.pdf'), unknownCsv('harbour-export.csv'), unreadable('kite-statement-nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'), upload('Statement_5678_Nov.pdf'), upload('harbour-export.csv', 'text/csv'), upload('kite-statement-nov.pdf'))
    const cards = await screen.findAllByRole('article')
    expect(cards).toHaveLength(4)
    // Ready: the account, the bank, the period and counts, how it ends, the file name.
    expect(cards[0]).toHaveTextContent('Joint Bills')
    expect(cards[0]).toHaveTextContent('Northbank')
    expect(cards[0]).toHaveTextContent('1 to 30 Nov')
    expect(cards[0]).toHaveTextContent('84 new, 3 already in')
    expect(cards[0]).toHaveTextContent('ends at £2,340.18, matches the statement')
    expect(cards[0]).toHaveTextContent('nov.pdf')
    expect(within(cards[0]).getByText('Ready')).toBeInTheDocument()
    // A new account asks for the one thing Njord cannot know.
    expect(cards[1]).toHaveTextContent('New account: Northbank ••5678 · GBP · Current account')
    expect(within(cards[1]).getByText('New account', { selector: 'span' })).toBeInTheDocument()
    expect(within(cards[1]).getByRole('button', { name: 'Create this account' })).toBeInTheDocument()
    expect(within(cards[2]).getByText('Needs you')).toBeInTheDocument()
    expect(within(cards[3]).getByText('Left out')).toBeInTheDocument()
    // Nothing imports yet: a line says why, and the side column counts.
    expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
    expect(screen.getByText(/Answer the 2 files marked Needs you or New account to import/)).toBeInTheDocument()
    const how = screen.getByRole('region', { name: 'How it works' })
    expect(within(how).getByText('4 files added')).toBeInTheDocument()
    expect(within(how).getByText('2 files need you')).toBeInTheDocument()
    expect(within(how).getByText('ready').previousElementSibling).toHaveTextContent('1')
    expect(within(how).getByText('need you').previousElementSibling).toHaveTextContent('2')
    expect(within(how).getByText('left out').previousElementSibling).toHaveTextContent('1')
    expect(api.post).not.toHaveBeenCalled()
  })

  it('an unknown CSV opens the columns sheet and then reads', async () => {
    const csv = upload('harbour-export.csv', 'text/csv')
    read(unknownCsv('harbour-export.csv'))
    read(file('harbour-export.csv', { targets: [target({ key: 'harbour-export.csv::1', account_id: 7, account_name: 'Alex Current', summary: { ...summary, read_as: 'Harbour' } })] }))
    const preview: FormatPreview = {
      header: ['Date', 'Description', 'Amount'], mapping, columns: [{ name: 'Date', role: 'date' }, { name: 'Description', role: 'description' }, { name: 'Amount', role: 'signed' }],
      check: [], unplaced: [], direction_values: [], raw_rows: [['01/12/2026', 'COFFEE', '-3.20']],
      rows: [{ line: 2, posted_on: '2026-12-01', description: 'COFFEE', amount_minor: -320, balance_minor: null, error: null }],
      row_count: 1, errors: 0, balance_check: { state: 'none', checked: 0, bad: 0, bad_lines: [] }, dates: null,
    }
    vi.mocked(api.upload).mockImplementation(async (path: string) => (path === '/imports/formats/preview' ? preview : { id: 3, bank: 'Harbour', header: preview.header, mapping, created_at: '2026-12-08T10:00:00' }) as never)
    renderAt(<StartPage />, '/start')
    await drop(csv)
    const card = (await screen.findByText('A CSV Njord does not know yet')).closest('article') as HTMLElement
    expect(card).toHaveTextContent('Njord has not seen this bank’s CSV before. Show it which column is which, once, and the next file from this bank goes straight through.')
    expect(within(card).getByText('Needs you')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Show Njord the columns' }))
    const sheet = await screen.findByRole('dialog', { name: 'Show Njord the columns' })
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith('/imports/formats/preview', csv))
    await userEvent.type(await within(sheet).findByLabelText('Which bank is this?'), 'Harbour')
    await userEvent.click(within(sheet).getByRole('button', { name: /^Save and continue/ }))
    // The files are read again, now through the columns Njord learned.
    await waitFor(() => expect(api.uploadMany).toHaveBeenCalledTimes(2))
    const again = await screen.findByText('Alex Current')
    expect(again.closest('article')).toHaveTextContent('Read as a Harbour CSV')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Import 1 file' })).toBeEnabled()
  })

  it('a shared header asks which bank, and the answer goes with the files', async () => {
    const csv = upload('transactions.csv', 'text/csv')
    read(unknownCsv('transactions.csv', [{ id: 3, bank: 'Harbour' }, { id: 4, bank: 'Kite' }]))
    read(file('transactions.csv', { targets: [target({ key: 'transactions.csv::1', summary: { ...summary, read_as: 'Kite' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(csv)
    const card = (await screen.findByText('Which bank is this?')).closest('article') as HTMLElement
    expect(card).toHaveTextContent('Harbour and Kite export CSVs with the same columns, so Njord cannot tell from the file.')
    expect(within(card).getByRole('button', { name: 'Harbour' })).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Another bank' })).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Kite' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', [csv], { assignments: '{}', formats: JSON.stringify({ 'transactions.csv': 4 }) }))
    expect(await screen.findByText('Read as a Kite CSV')).toBeInTheDocument()
    // And the same answer goes with the import.
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [file('transactions.csv', { targets: [target({ result: { status: 'imported', added: 84, message: '', batch_id: 5 } })] })] })
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', [csv], { assignments: '{}', formats: JSON.stringify({ 'transactions.csv': 4 }) }))
  })

  it('an unreadable PDF says to download the CSV, is left out, and never blocks', async () => {
    read(file('nov.pdf'), unreadable('kite-statement-nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'), upload('kite-statement-nov.pdf'))
    const card = (await screen.findByText(/this PDF is not a statement Njord knows/)).closest('article') as HTMLElement
    expect(card).toHaveTextContent('Download the CSV from your bank instead: any bank’s CSV works.')
    expect(within(card).getByText('Left out')).toBeInTheDocument()
    expect(card).toHaveTextContent('kite-statement-nov.pdf')
    expect(await screen.findByRole('button', { name: 'Import 1 file' })).toBeEnabled()
    expect(screen.queryByText(/marked Needs you/)).not.toBeInTheDocument()
  })

  it('says it is importing, and cannot be pressed again, while the import is under way', async () => {
    read(file('nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'))
    let finish!: (v: unknown) => void
    vi.mocked(api.uploadMany).mockImplementationOnce(() => new Promise((r) => (finish = r)))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByRole('button', { name: 'Importing…' })).toBeDisabled()
    finish({ files: [file('nov.pdf', { targets: [target({ result: { status: 'imported', added: 84, message: '', batch_id: 11 } })] })] })
    expect(await screen.findByRole('heading', { name: 'Your statements are in', level: 1 })).toBeInTheDocument()
  })

  it('imports every ready file, then points to the Overview and quietens the drop zone', async () => {
    read(file('nov.pdf'), file('oct.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'), upload('oct.pdf'))
    expect(await screen.findByText('2 files, all ready')).toBeInTheDocument()
    expect(screen.getByTestId('drop-zone')).toHaveAttribute('data-tone', 'accent')
    vi.mocked(api.uploadMany).mockResolvedValueOnce({
      files: [
        file('nov.pdf', { targets: [target({ result: { status: 'imported', added: 84, message: '', batch_id: 11 } })] }),
        file('oct.pdf', { targets: [target({ key: 'oct.pdf::1', result: { status: 'imported', added: 91, message: '', batch_id: 12 } })] }),
      ],
    })
    await userEvent.click(screen.getByRole('button', { name: 'Import 2 files' }))
    expect(await screen.findByRole('heading', { name: 'Your statements are in', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'See your Overview' })).toHaveAttribute('href', '/')
    expect(screen.getByText(/175 transactions and 2 balances added to Joint Bills/)).toBeInTheDocument()
    expect(screen.getAllByText('Imported')).toHaveLength(2)
    expect(screen.getAllByRole('button', { name: /^Undo/ })).toHaveLength(2)
    expect(screen.getByTestId('drop-zone')).toHaveAttribute('data-tone', 'quiet')
    expect(screen.queryByRole('button', { name: /^Import \d/ })).not.toBeInTheDocument()
  })

  it('says balances were not recorded when a CSV had none', async () => {
    read(file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, read_as: 'Kite' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('kite.csv', 'text/csv'))
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, read_as: 'Kite' }, result: { status: 'imported', added: 9, message: '', batch_id: 4, balances_recorded: false } })] })] })
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByText(/no balances were recorded/i)).toBeInTheDocument()
  })

  it('on a phone it still reads the same, with Skip for now in the header', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    renderAt(<StartPage />, '/start')
    expect(await screen.findByRole('heading', { name: 'Start with your statements' })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Skip for now' })).toHaveLength(1)
  })

  it('the demo shows text only: no drop zone, no uploads', async () => {
    vi.mocked(isDemo).mockReturnValue(true)
    renderAt(<StartPage />, '/start')
    expect(await screen.findByRole('heading', { name: 'Start with your statements', level: 1 })).toBeInTheDocument()
    expect(screen.getByText(/The demo does not read files/)).toBeInTheDocument()
    expect(screen.queryByTestId('drop-zone')).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Statements/)).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'How it works' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Skip for now' })).toHaveAttribute('href', '/')
  })

  it('imports a file with one ready account and one with nothing new, and says what happened to each', async () => {
    const two = (extra: Partial<InboxTarget> = {}) =>
      file('revolut.pdf', {
        targets: [target({ key: 'revolut.pdf::GBP', account_name: 'Revolut GBP' }), target({ key: 'revolut.pdf::EUR', account_id: 8, account_name: 'Revolut EUR', summary: { ...summary, new: 0, duplicate: 9 }, ...extra })],
      })
    read(two())
    renderAt(<StartPage />, '/start')
    await drop(upload('revolut.pdf'))
    const cards = await screen.findAllByRole('article')
    expect(cards.map((c) => within(c).getByText(/^(Ready|Left out)$/).textContent)).toEqual(['Ready', 'Left out'])
    expect(screen.queryByText(/marked Needs you/)).not.toBeInTheDocument()
    const result = file('revolut.pdf', {
      targets: [
        target({ key: 'revolut.pdf::GBP', account_name: 'Revolut GBP', result: { status: 'imported', added: 84, message: '', batch_id: 6 } }),
        target({ key: 'revolut.pdf::EUR', account_id: 8, account_name: 'Revolut EUR', result: { status: 'nothing new', added: 0, message: '' } }),
      ],
    })
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [result] })
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', expect.any(Array), { assignments: '{}' }))
    expect(await screen.findByText('Imported')).toBeInTheDocument()
    expect(screen.getByText('Left out')).toBeInTheDocument()
    expect(screen.getByText('Nothing new: everything in this file is already in.')).toBeInTheDocument()
  })

  it('a file with a ready account and one that needs an answer waits until it is answered', async () => {
    const mixed = file('two.pdf', {
      targets: [
        target({ key: 'two.pdf::1', account_name: 'Joint Bills' }),
        target({ key: 'two.pdf::2', account_id: null, account_name: null, summary: {}, suggested_account_id: null }),
      ],
    })
    read(mixed)
    renderAt(<StartPage />, '/start')
    await drop(upload('two.pdf'))
    await screen.findAllByRole('article')
    expect(screen.getByText(/Answer the file marked Needs you/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Import \d/ })).not.toBeInTheDocument()
    read(file('two.pdf', { targets: [target({ key: 'two.pdf::1' }), target({ key: 'two.pdf::2', account_id: 7, account_name: 'Alex Current' })] }))
    await userEvent.selectOptions(screen.getByLabelText(/Account for two\.pdf/), '7')
    expect(await screen.findByRole('button', { name: 'Import 1 file' })).toBeEnabled()
  })

  it('names the account on "Import anyway", with one answer for two warned accounts in a file', async () => {
    const warn = ['looks like a copy of what is already in']
    read(file('dup.pdf', { targets: [target({ key: 'dup.pdf::1', summary: { ...summary, warnings: warn } }), target({ key: 'dup.pdf::2', account_name: 'Alex Current', summary: { ...summary, warnings: warn } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('dup.pdf'))
    await screen.findAllByRole('article')
    expect(screen.getAllByRole('button', { name: 'Import Joint Bills and Alex Current anyway' })).toHaveLength(1)
    expect(screen.getByText('These accounts are in one file, so one answer covers them all.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Import Joint Bills and Alex Current anyway' }))
    expect(screen.getAllByText('Ready')).toHaveLength(2)
  })

  it('a file that replaces one of the same name asks again: a waved-through warning', async () => {
    const warned = (name: string) => file(name, { targets: [target({ key: `${name}::1`, summary: { ...summary, warnings: ['looks like a copy of what is already in'] } })] })
    read(warned('copy.csv'))
    renderAt(<StartPage />, '/start')
    await drop(upload('copy.csv', 'text/csv'))
    await userEvent.click(await screen.findByRole('button', { name: 'Import Joint Bills anyway' }))
    expect(screen.getByText('Ready')).toBeInTheDocument()
    read(warned('copy.csv'))
    await drop(upload('copy.csv', 'text/csv'))
    expect(await screen.findByRole('button', { name: 'Import Joint Bills anyway' })).toBeInTheDocument()
    expect(screen.getByText('Needs you')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Import \d/ })).not.toBeInTheDocument()
  })

  it('a file that replaces one of the same name asks again: the bank chosen', async () => {
    const shared = () => unknownCsv('transactions.csv', [{ id: 3, bank: 'Harbour' }, { id: 4, bank: 'Kite' }])
    read(shared())
    read(file('transactions.csv', { targets: [target({ key: 'transactions.csv::1', summary: { ...summary, read_as: 'Kite' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('transactions.csv', 'text/csv'))
    await userEvent.click(await screen.findByRole('button', { name: 'Kite' }))
    expect(await screen.findByText('Read as a Kite CSV')).toBeInTheDocument()
    read(shared())
    await drop(upload('transactions.csv', 'text/csv'))
    expect(await screen.findByText('Which bank is this?')).toBeInTheDocument()
    expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: '{}' })
  })

  it('a CSV sent to an account by its format says so, and "Not this account?" chooses another that goes with the files', async () => {
    const byFormat = (extra: Partial<InboxTarget> = {}) =>
      file('harbour-sam.csv', { targets: [target({ key: 'harbour-sam.csv::1', account_id: 7, account_name: 'Alex Current', matched_by: 'format', summary: { ...summary, read_as: 'Harbour' }, ...extra })] })
    read(byFormat())
    renderAt(<StartPage />, '/start')
    await drop(upload('harbour-sam.csv', 'text/csv'))
    const card = (await screen.findByText('Alex Current', { selector: 'p' })).closest('article') as HTMLElement
    expect(within(card).getByText('Njord chose this because Harbour’s files have gone there before.')).toBeInTheDocument()
    expect(within(card).getByText('Ready')).toBeInTheDocument()
    // It does not block the import.
    expect(screen.getByRole('button', { name: 'Import 1 file' })).toBeEnabled()
    await userEvent.click(within(card).getByRole('button', { name: 'Not this account?' }))
    const pick = within(card).getByLabelText(/Account for harbour-sam\.csv/)
    expect(pick).toHaveValue('7')
    read(byFormat({ account_id: 3, account_name: 'Joint Bills', matched_by: null }))
    await userEvent.selectOptions(pick, '3')
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ 'harbour-sam.csv::1': 3 }) }))
    expect(await screen.findByText('Joint Bills', { selector: 'p' })).toBeInTheDocument()
    expect(screen.queryByText(/Njord chose this because/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Not this account?' })).not.toBeInTheDocument()
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [byFormat({ account_id: 3, account_name: 'Joint Bills', matched_by: null, result: { status: 'imported', added: 9, message: '', batch_id: 8 } })] })
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', expect.any(Array), { assignments: JSON.stringify({ 'harbour-sam.csv::1': 3 }) }))
  })

  it('a card matched by the account number shows neither the line nor the control', async () => {
    read(file('nov.pdf', { targets: [target({ matched_by: null })] }), file('old.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'), upload('old.pdf'))
    await screen.findAllByRole('article')
    expect(screen.queryByText(/Njord chose this because/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Not this account?' })).not.toBeInTheDocument()
  })

  it('only an imported CSV that added payments can say no balances were recorded, not a blocked result', async () => {
    read(file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, read_as: 'Kite' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('kite.csv', 'text/csv'))
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, read_as: 'Kite' }, result: { status: 'blocked', added: 0, message: 'The balances do not add up', balances_recorded: false } })] })] })
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByText('Left out')).toBeInTheDocument()
    expect(screen.getByText('The balances do not add up')).toBeInTheDocument()
    expect(screen.queryByText(/blocked/)).not.toBeInTheDocument()
    expect(screen.queryByText(/running balance/)).not.toBeInTheDocument()
  })

  it('a balance note is a quiet line on a ready card, never a question', async () => {
    const note = 'Njord will not record balances from this file: this file has no balance column.'
    const kite = (extra: Partial<InboxTarget> = {}) => file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, balances_new: 0, read_as: 'Kite', balance_note: note }, ...extra })] })
    read(kite())
    renderAt(<StartPage />, '/start')
    await drop(upload('kite.csv', 'text/csv'))
    const card = (await screen.findByText(note)).closest('article') as HTMLElement
    expect(within(card).getByText('Ready')).toBeInTheDocument()
    expect(within(card).getByText(note)).toHaveClass('text-muted')
    expect(within(card).queryByRole('button', { name: /anyway/ })).not.toBeInTheDocument()
    const done = 'Balances were not recorded: this file has no balance column.'
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [kite({ result: { status: 'imported', added: 84, message: '', batch_id: 4, balances: 0, balances_recorded: false, balance_note: done } })] })
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByText(done)).toBeInTheDocument()
    expect(screen.queryByText(note)).not.toBeInTheDocument()
    expect(screen.queryByText(/found no running balance/)).not.toBeInTheDocument()
  })

  it('a card with a real warning still needs an answer beside one with a balance note', async () => {
    const note = 'Njord will not record balances from this file: this file has no balance column.'
    read(file('kite.csv', { targets: [target({ key: 'kite.csv::1', summary: { ...summary, read_as: 'Kite', balance_note: note } })] }), file('dup.pdf', { targets: [target({ key: 'dup.pdf::1', summary: { ...summary, warnings: ['looks like a copy of what is already in'] } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('kite.csv', 'text/csv'), upload('dup.pdf'))
    const cards = await screen.findAllByRole('article')
    expect(cards.map((c) => within(c).getByText(/^(Ready|Needs you)$/).textContent)).toEqual(['Ready', 'Needs you'])
    expect(screen.queryByRole('button', { name: /^Import \d/ })).not.toBeInTheDocument()
  })

  it('"Not this account?" offers to create the account the file proposes', async () => {
    const proposal = { institution: 'Harbour', type: 'current', currency: 'GBP', name: 'Harbour account', ref: null }
    read(file('harbour-sam.csv', { targets: [target({ key: 'harbour-sam.csv::', account_id: 7, account_name: 'Alex Current', matched_by: 'format', proposal, summary: { ...summary, read_as: 'Harbour' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('harbour-sam.csv', 'text/csv'))
    const card = (await screen.findByText('Alex Current', { selector: 'p' })).closest('article') as HTMLElement
    await userEvent.click(within(card).getByRole('button', { name: 'Not this account?' }))
    await userEvent.click(within(card).getByRole('button', { name: 'Create this account' }))
    expect(await screen.findByRole('dialog', { name: 'Create this account' })).toBeInTheDocument()
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Harbour account')
  })

  it('a file with rows Njord cannot read says why it is left out, before and after the import', async () => {
    const why = '1 row cannot be read (line 9: the date is not readable)'
    const total = (extra: Partial<InboxTarget> = {}) =>
      file('harbour.csv', { targets: [target({ key: 'harbour.csv::', summary: { new: 6, duplicate: 0, error: 1, warnings: ['1 new row has the same date and amount as transactions already imported from a different kind of file.'], can_commit: false, detail: why, read_as: 'Harbour', balances_new: 0 }, ...extra })] })
    read(total(), file('nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('harbour.csv', 'text/csv'), upload('nov.pdf'))
    const card = (await screen.findByText('Left out')).closest('article') as HTMLElement
    expect(within(card).getAllByText(why)).toHaveLength(1)
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [total({ result: { status: 'blocked', added: 0, message: why, batch_id: null, balances: 0, balances_recorded: false } }), file('nov.pdf', { targets: [target({ result: { status: 'imported', added: 84, message: '', batch_id: 11 } })] })] })
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByText('Imported')).toBeInTheDocument()
    const after = screen.getByText('Left out').closest('article') as HTMLElement
    expect(within(after).getAllByText(why)).toHaveLength(1)
    expect(screen.queryByText(/blocked/)).not.toBeInTheDocument()
  })

  it('the Undo confirm after a CSV import names the balances the import recorded', async () => {
    read(file('kite.csv', { targets: [target({ key: 'kite.csv::', summary: { ...summary, new: 6, balances_new: 0, read_as: 'Kite' } })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('kite.csv', 'text/csv'))
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [file('kite.csv', { targets: [target({ key: 'kite.csv::', summary: { ...summary, new: 6, balances_new: 0, read_as: 'Kite' }, result: { status: 'imported', added: 6, message: '', batch_id: 4, balances: 5, balances_recorded: true } })] })] })
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    expect(await screen.findByText(/6 payments added, 5 balances/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Undo kite.csv' }))
    const dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('The 6 payments and 5 balances it added are removed. Map the columns again afterwards if they were wrong.')
  })

  it('the Undo confirm after a statement import does not speak of columns', async () => {
    read(file('nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'))
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [file('nov.pdf', { targets: [target({ result: { status: 'imported', added: 84, message: '', batch_id: 11, balances: 2, balances_recorded: true } })] })] })
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Undo nov.pdf' }))
    const dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('The 84 payments and 2 balances it added are removed.')
    expect(dialog).not.toHaveTextContent(/columns/)
  })
})
