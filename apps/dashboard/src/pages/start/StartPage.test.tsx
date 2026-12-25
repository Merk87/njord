import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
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

  it('takes no answer and no new file while importing, so the result stays with its Undo', async () => {
    read(file('dec.pdf', { targets: [target({ key: 'dec.pdf::1', account_id: 7, account_name: 'Alex Current', matched_by: 'balance' })] }))
    renderAt(<StartPage />, '/start')
    await drop(upload('dec.pdf'))
    await userEvent.click(await screen.findByRole('button', { name: 'Not this account?' }))
    let finish!: (v: unknown) => void
    vi.mocked(api.uploadMany).mockImplementationOnce(() => new Promise((r) => (finish = r)) as never)
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
    expect(screen.getByLabelText(/Account for dec\.pdf/)).toBeDisabled()
    expect(screen.getByLabelText(/Statements/)).toBeDisabled()
    await userEvent.selectOptions(screen.getByLabelText(/Account for dec\.pdf/), '3')
    fireEvent.drop(screen.getByTestId('drop-zone'), { dataTransfer: { types: ['Files'], files: [upload('jan.pdf')] } })
    expect(api.uploadMany).toHaveBeenCalledTimes(2)
    await act(async () => finish({ files: [file('dec.pdf', { targets: [target({ key: 'dec.pdf::1', account_id: 7, account_name: 'Alex Current', result: { status: 'imported', added: 84, message: '', batch_id: 11 } })] })] }))
    expect(screen.getByRole('article')).toHaveTextContent('Alex Current')
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
  })

  it('keeps what was imported, with its Undo, beside files added afterwards', async () => {
    read(file('nov.pdf'))
    renderAt(<StartPage />, '/start')
    await drop(upload('nov.pdf'))
    read(file('nov.pdf', { targets: [target({ key: 'nov.pdf::1', result: { status: 'imported', added: 84, message: '', batch_id: 11 } })] }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import 1 file' }))
    await screen.findByRole('heading', { name: 'Your statements are in' })
    read(file('dec.pdf'))
    await drop(upload('dec.pdf'))
    expect(await screen.findByRole('button', { name: 'Import 1 file' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Undo nov.pdf' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Start with your statements' })).toBeInTheDocument()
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

  describe('a file that could be either person’s', () => {
    const accounts = [
      { id: 3, name: 'Joint Revolut', institution: 'Revolut', owners: [1, 2] },
      { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
      { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
    ]
    const key = 'dec.pdf::Revolut GBP'
    const asks = (extra: Partial<InboxTarget> = {}) =>
      file('dec.pdf', {
        targets: [
          target({
            key, kind: 'Revolut statement', account_id: null, account_name: null, choices: accounts, summary: {},
            proposal: { institution: 'Revolut', type: 'current', currency: 'GBP', name: 'Revolut GBP', ref: null },
            possible_account_ids: [4, 5], suggested_account_id: null, ...extra,
          }),
        ],
      })
    const open = async (extra: Partial<InboxTarget> = {}) => {
      read(asks(extra))
      renderAt(<StartPage />, '/start')
      await drop(upload('dec.pdf'))
      return screen.findByRole('article', { name: 'dec.pdf' })
    }
    const uses = (card: HTMLElement) => within(card).getAllByRole('button', { name: /^Use / })

    it('asks whose it is, with a button and its owner for each account it could be', async () => {
      const card = await open()
      expect(card).toHaveTextContent('Whose statement is this?')
      expect(card).toHaveTextContent('Revolut statement')
      expect(within(card).getByText('Needs you')).toBeInTheDocument()
      expect(card).toHaveTextContent('Njord cannot tell from the file, so this part waits until you choose.')
      expect(uses(card).map((b) => b.textContent)).toEqual(['Use Alex RevolutAlex', 'Use Sam RevolutSam'])
      expect(card).not.toHaveTextContent('Likely')
    })

    it('choosing an account previews with it', async () => {
      const card = await open()
      await userEvent.click(within(card).getByRole('button', { name: /^Use Sam Revolut/ }))
      await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ [key]: 5 }) }))
    })

    it('puts the likely account first and says so', async () => {
      const card = await open({ suggested_account_id: 5 })
      expect(uses(card).map((b) => b.textContent)).toEqual(['Use Sam RevolutSamLikely', 'Use Alex RevolutAlex'])
    })

    it('follows the server’s order when none is likely', async () => {
      const card = await open({ possible_account_ids: [5, 4] })
      expect(uses(card).map((b) => b.textContent)).toEqual(['Use Sam RevolutSam', 'Use Alex RevolutAlex'])
    })

    it('also offers a new account and every open account, without repeating the suggestion', async () => {
      const card = await open({ suggested_account_id: 5 })
      expect(within(card).getByRole('button', { name: 'Create this account' })).toBeInTheDocument()
      const list = within(card).getByLabelText(/one I have/)
      expect(list).toHaveValue('')
      expect(within(list).getAllByRole('option')).toHaveLength(4)
      expect(uses(card)).toHaveLength(2)
    })

    it('names both owners of a joint account', async () => {
      const card = await open({ possible_account_ids: [3, 5] })
      expect(uses(card)[0]).toHaveTextContent('Alex and Sam')
    })

    it('cannot be imported while the question is open', async () => {
      read(file('nov.pdf'), asks())
      renderAt(<StartPage />, '/start')
      await drop(upload('nov.pdf'), upload('dec.pdf'))
      await screen.findByText('Whose statement is this?')
      expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
    })

    it('offers no “Import anyway” for another part of the same file', async () => {
      const warned = target({ key: 'dec.pdf::Revolut EUR', account_id: 3, summary: { ...summary, warnings: ['looks like a copy'] } })
      read(file('dec.pdf', { targets: [warned, ...asks().targets] }))
      renderAt(<StartPage />, '/start')
      await drop(upload('dec.pdf'))
      await screen.findByText('Whose statement is this?')
      expect(screen.queryByRole('button', { name: /anyway/ })).not.toBeInTheDocument()
      expect(screen.getByText('Say whose statement the rest of this file is first.')).toBeInTheDocument()
    })
  })

  describe('a file Njord gave to an account from its balance', () => {
    const accounts = [
      { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
      { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
    ]
    const key = 'dec.pdf::Revolut GBP'
    const why = 'Njord chose this because the file starts at the balance this account had reached.'
    const warning = 'looks like a copy of what is already in'
    const dec = (extra: Partial<InboxTarget> = {}) =>
      file('dec.pdf', {
        targets: [
          target({
            key, kind: 'Revolut statement', account_id: 5, account_name: 'Sam Revolut', matched_by: 'balance', choices: accounts,
            proposal: { institution: 'Revolut', type: 'current', currency: 'GBP', name: 'Revolut GBP', ref: null }, ...extra,
          }),
        ],
      })
    const open = async (extra: Partial<InboxTarget> = {}) => {
      read(dec(extra))
      renderAt(<StartPage />, '/start')
      await drop(upload('dec.pdf'))
      return screen.findByRole('article', { name: 'dec.pdf' })
    }

    it('says why on a ready card and offers another account', async () => {
      const card = await open()
      expect(within(card).getByText('Ready')).toBeInTheDocument()
      expect(within(card).getByText(why)).toBeInTheDocument()
      expect(within(card).getByRole('button', { name: 'Not this account?' })).toBeInTheDocument()
    })

    it('says the same on a card in review', async () => {
      const card = await open({ summary: { ...summary, warnings: [warning] } })
      expect(within(card).getByText('Needs you')).toBeInTheDocument()
      expect(within(card).getByText(why)).toBeInTheDocument()
      expect(within(card).getByRole('button', { name: 'Not this account?' })).toBeInTheDocument()
    })

    it('imports into the account chosen after "Not this account?", not the one first shown', async () => {
      const card = await open()
      await userEvent.click(within(card).getByRole('button', { name: 'Not this account?' }))
      const alex = { account_id: 4, account_name: 'Alex Revolut', matched_by: null }
      read(dec(alex))
      await userEvent.selectOptions(within(card).getByLabelText(/one I have/), '4')
      await screen.findByText('Alex Revolut', { selector: 'p' })
      expect(screen.queryByText(why)).not.toBeInTheDocument()
      read(dec({ ...alex, result: { status: 'imported', added: 84, message: '', batch_id: 8 } }))
      await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
      await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', expect.any(Array), { assignments: JSON.stringify({ [key]: 4 }) }))
    })

    it('keeps the words for a format match, on ready cards only', async () => {
      const words = 'Njord chose this because this bank’s files have gone there before.'
      const card = await open({ matched_by: 'format' })
      expect(within(card).getByText(words)).toBeInTheDocument()
      expect(within(card).queryByText(why)).not.toBeInTheDocument()
      read(dec({ matched_by: 'format', summary: { ...summary, warnings: [warning] } }))
      await drop(upload('dec.pdf'))
      await screen.findByText(warning)
      expect(screen.queryByText(words)).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Not this account?' })).not.toBeInTheDocument()
    })
  })

  describe('answers given while Njord is still reading', () => {
    const accounts = [
      { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
      { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
    ]
    const gbp = 'dec.pdf::Revolut GBP'
    const usd = 'dec.pdf::Revolut USD'
    const part = (key: string, account?: number) =>
      target({
        key, kind: 'Revolut statement', choices: accounts, possible_account_ids: account ? [] : [4, 5],
        account_id: account ?? null, account_name: accounts.find((a) => a.id === account)?.name ?? null,
      })
    const dec = (...targets: InboxTarget[]) => ({ files: [file('dec.pdf', { targets })] })
    // A preview that answers only when the test says so.
    const delayed = () => {
      let answer!: (v: unknown) => void
      let fail!: (e: unknown) => void
      vi.mocked(api.uploadMany).mockImplementationOnce(() => new Promise((ok, no) => { answer = ok; fail = no }) as never)
      return { answer: (v: unknown) => act(async () => answer(v)), fail: () => act(async () => fail(new Error('offline'))) }
    }
    const sent = () => JSON.parse((vi.mocked(api.uploadMany).mock.lastCall?.[2] as { assignments: string }).assignments)
    const use = (i: number, name: string) => userEvent.click(within(screen.getAllByRole('article')[i]).getByRole('button', { name: new RegExp(`^Use ${name}`) }))
    const add = async (...targets: InboxTarget[]) => {
      vi.mocked(api.uploadMany).mockResolvedValueOnce(dec(...targets))
      renderAt(<StartPage />, '/start')
      await drop(upload('dec.pdf'))
      await screen.findAllByText('Whose statement is this?')
    }

    it('keeps the latest choice when the earlier one is read last', async () => {
      await add(part(gbp))
      const alex = delayed()
      const sam = delayed()
      await use(0, 'Alex Revolut')
      await use(0, 'Sam Revolut')
      expect(sent()).toEqual({ [gbp]: 5 })
      await sam.answer(dec(part(gbp, 5)))
      await alex.answer(dec(part(gbp, 4)))
      expect(screen.getByRole('article')).toHaveTextContent('Sam Revolut')
      expect(screen.getByRole('article')).not.toHaveTextContent('Alex Revolut')
      vi.mocked(api.uploadMany).mockResolvedValueOnce(dec(part(gbp, 5)))
      await userEvent.click(screen.getByRole('button', { name: 'Import 1 file' }))
      expect(sent()).toEqual({ [gbp]: 5 })
    })

    it('keeps both answers when two parts are answered in quick succession', async () => {
      await add(part(gbp), part(usd))
      const first = delayed()
      const second = delayed()
      await use(0, 'Alex Revolut')
      await use(1, 'Sam Revolut')
      expect(sent()).toEqual({ [gbp]: 4, [usd]: 5 })
      // The first read is out of date: it neither shows nor lets the import start.
      await first.answer(dec(part(gbp, 4), part(usd)))
      expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
      await second.answer(dec(part(gbp, 4), part(usd, 5)))
      expect(screen.queryByText('Whose statement is this?')).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Import 1 file' })).toBeEnabled()
    })

    it('says nothing of a failure that a later read has replaced', async () => {
      await add(part(gbp))
      const alex = delayed()
      const sam = delayed()
      await use(0, 'Alex Revolut')
      await use(0, 'Sam Revolut')
      await sam.answer(dec(part(gbp, 5)))
      await alex.fail()
      expect(screen.queryByText('Could not reach the server')).not.toBeInTheDocument()
    })

    it('does not bring back a file removed while it was being read', async () => {
      await add(part(gbp))
      const alex = delayed()
      await use(0, 'Alex Revolut')
      await userEvent.click(screen.getByRole('button', { name: 'Remove dec.pdf' }))
      await alex.answer(dec(part(gbp, 4)))
      expect(screen.queryByRole('article')).not.toBeInTheDocument()
    })

    it('takes no answer from a card whose file is being replaced, and asks again', async () => {
      await add(part(gbp))
      const sams = delayed()
      await drop(upload('dec.pdf'))
      expect(screen.queryByRole('button', { name: /^Use / })).not.toBeInTheDocument()
      expect(screen.getByRole('article')).toHaveTextContent('Reading dec.pdf…')
      await sams.answer(dec(part(gbp)))
      expect(screen.getByRole('article')).toHaveTextContent('Whose statement is this?')
      expect(api.uploadMany).toHaveBeenCalledTimes(2)
      expect(sent()).toEqual({})
      expect(screen.queryByRole('button', { name: /^Import/ })).not.toBeInTheDocument()
    })

    it('does not give the replacement an account that was still being made for the old file', async () => {
      const proposal = { institution: 'Revolut', type: 'current', currency: 'GBP', name: 'Revolut GBP', ref: null }
      await add({ ...part(gbp), proposal })
      let made!: (v: unknown) => void
      vi.mocked(api.post).mockImplementationOnce(() => new Promise((ok) => { made = ok }) as never)
      await userEvent.click(screen.getByRole('button', { name: 'Create this account' }))
      await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Create' }))
      vi.mocked(api.uploadMany).mockResolvedValueOnce(dec({ ...part(gbp), proposal }))
      await drop(upload('dec.pdf'))
      await screen.findByText('Whose statement is this?')
      await act(async () => made({ id: 4, name: 'Alex Revolut' }))
      expect(api.uploadMany).toHaveBeenCalledTimes(2)
    })
  })
})
