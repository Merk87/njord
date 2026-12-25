import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { FormatPreview, ImportFormat, ImportMapping } from '../../types'
import { ColumnsSheet } from './ColumnsSheet'

const file = new File(['not read by the sheet'], 'harbour-export.csv', { type: 'text/csv' })

const mapping: ImportMapping = {
  date: 'Date', date_order: 'dmy', description: ['Description'], amount: { money_in: 'Paid in', money_out: 'Paid out' },
  decimal: '.', balance: 'Balance', account: null, category: null, currency: 'GBP', balance_owed: false,
}
const header = ['Date', 'Type', 'Description', 'Paid out', 'Paid in', 'Balance']
const roles = (): FormatPreview['columns'] => [
  { name: 'Date', role: 'date' }, { name: 'Type', role: null }, { name: 'Description', role: 'description' },
  { name: 'Paid out', role: 'money_out' }, { name: 'Paid in', role: 'money_in' }, { name: 'Balance', role: 'balance' },
]
const preview = (extra: Partial<FormatPreview> = {}): FormatPreview => ({
  header, mapping, columns: roles(), check: [], unplaced: ['Type'], direction_values: [],
  raw_rows: [['01/06/2026', 'Transfer in', 'FROM JOINT BILLS', '', '400.00', '8,250.00'], ['02/06/2026', 'Interest', 'INTEREST PAID', '', '18.42', '8,268.42']],
  rows: [
    { line: 2, posted_on: '2026-06-01', description: 'FROM JOINT BILLS', amount_minor: 40000, balance_minor: 825000, error: null },
    { line: 3, posted_on: '2026-06-02', description: 'INTEREST PAID', amount_minor: 1842, balance_minor: 826842, error: null },
    { line: 4, posted_on: '2026-06-09', description: 'TO SAM CURRENT', amount_minor: -25000, balance_minor: 801842, error: null },
  ],
  row_count: 212, errors: 0, balance_check: { state: 'ok', checked: 211, bad: 0, bad_lines: [] },
  dates: { both_ways: false, first: '2026-06-01', last: '2026-11-30', other_first: null, other_last: null }, ...extra,
})
const saved: ImportFormat = { id: 3, bank: 'Harbour', header, mapping, created_at: '2026-12-08T10:00:00' }

function show() {
  const onSaved = vi.fn()
  const onClose = vi.fn()
  render(<ColumnsSheet file={file} onSaved={onSaved} onClose={onClose} />)
  return { onSaved, onClose }
}
const sentMapping = (call: number): ImportMapping => JSON.parse((vi.mocked(api.upload).mock.calls[call][2] as Record<string, string>).mapping)
const ready = () => screen.findByLabelText('Date')

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.upload).mockResolvedValue(preview())
})

describe('Show Njord the columns', () => {
  it('prefills from the guess and marks what to check', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ check: ['date_order'], dates: { both_ways: true, first: '2026-12-01', last: '2026-12-07', other_first: '2026-01-12', other_last: '2026-07-12' } }))
    show()
    expect(screen.getByRole('dialog', { name: 'Show Njord the columns' })).toBeInTheDocument()
    expect(await ready()).toHaveValue('Date')
    // The first look sends the file alone, so the server answers with its guess.
    expect(api.upload).toHaveBeenCalledWith('/imports/formats/preview', file)
    expect(screen.getByLabelText('Description')).toHaveValue('Description')
    expect(screen.getByLabelText('Money in')).toHaveValue('Paid in')
    expect(screen.getByLabelText('Money out')).toHaveValue('Paid out')
    expect(screen.getByLabelText('Balance')).toHaveValue('Balance')
    expect(screen.getByLabelText('Account')).toHaveValue('')
    expect(screen.getByLabelText('Currency')).toHaveValue('GBP')
    expect(screen.getByRole('button', { name: 'Money in and out' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Everyday or savings' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByLabelText('Which bank is this?')).toHaveValue('')
    // The date order is the part Njord is unsure of: it says so in words, next to the date.
    expect(screen.getAllByText('Check this')).toHaveLength(1)
    expect(screen.getByText('Njord has a guess. One part needs you.')).toBeInTheDocument()
    expect(screen.getByText(/harbour-export\.csv/)).toBeInTheDocument()
    expect(screen.getByText(/212 rows, 6 columns/)).toBeInTheDocument()
  })

  it('never says format or mapping', async () => {
    show()
    await ready()
    expect(screen.getByRole('dialog').textContent).not.toMatch(/format|mapping/i)
  })

  it('previews again when a column changes, after a short wait, and sends the whole mapping as text', async () => {
    show()
    await userEvent.selectOptions(await screen.findByLabelText('Money in'), 'Paid out')
    expect(api.upload).toHaveBeenCalledTimes(1) // not yet: it waits to see if you change more
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2))
    expect(api.upload).toHaveBeenLastCalledWith('/imports/formats/preview', file, { mapping: expect.any(String) })
    expect(sentMapping(1).amount).toEqual({ money_in: 'Paid out', money_out: 'Paid out' })
  })

  it('asks once for a burst of changes', async () => {
    show()
    const currency = await screen.findByLabelText('Currency')
    await userEvent.selectOptions(currency, 'USD')
    await userEvent.selectOptions(currency, 'EUR')
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2))
    await new Promise((r) => setTimeout(r, 450))
    expect(api.upload).toHaveBeenCalledTimes(2)
    expect(sentMapping(1).currency).toBe('EUR')
  })

  it('ignores an earlier answer that arrives after a later one', async () => {
    const late = (rows: string) => preview({ rows: [{ line: 2, posted_on: '2026-06-01', description: rows, amount_minor: 100, balance_minor: null, error: null }] })
    let releaseSlow: (p: FormatPreview) => void = () => {}
    vi.mocked(api.upload)
      .mockResolvedValueOnce(preview())
      .mockImplementationOnce(() => new Promise<FormatPreview>((r) => (releaseSlow = r)))
      .mockResolvedValueOnce(late('NEWER READING'))
    show()
    const currency = await screen.findByLabelText('Currency')
    await userEvent.selectOptions(currency, 'USD')
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2))
    await userEvent.selectOptions(currency, 'EUR')
    expect(await screen.findByText('NEWER READING')).toBeInTheDocument()
    releaseSlow(late('OLDER READING'))
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.queryByText('OLDER READING')).not.toBeInTheDocument()
    expect(screen.getByText('NEWER READING')).toBeInTheDocument()
  })

  it('shows the file as it is, each column tagged with its job', async () => {
    show()
    await ready()
    const table = await screen.findByRole('table', { name: 'The file, first rows as they are' })
    expect(await within(table).findByText('FROM JOINT BILLS')).toBeInTheDocument()
    expect(within(table).getByText('Not used')).toBeInTheDocument()
    expect(within(table).getAllByText('Money out').length).toBeGreaterThan(0)
    expect(within(table).getByText('8,250.00')).toBeInTheDocument()
  })

  it('shows the file’s cells from the server, in any text, without reading the file itself', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ raw_rows: [['01/06/2026', 'Transfer in', 'CAFÉ ; BAR', '£5.00', '', '8,250.00']] }))
    const text = vi.spyOn(file, 'text')
    show()
    const table = await screen.findByRole('table', { name: 'The file, first rows as they are' })
    expect(within(table).getByText('£5.00')).toBeInTheDocument()
    expect(within(table).getByText('CAFÉ ; BAR')).toBeInTheDocument()
    expect(text).not.toHaveBeenCalled()
  })

  it('shows the rows as Njord reads them with signed amounts and balances', async () => {
    show()
    await ready()
    const table = screen.getByRole('table', { name: 'As Njord reads them' })
    expect(within(table).getByText('+£400.00')).toBeInTheDocument()
    expect(within(table).getByText('−£250.00')).toBeInTheDocument()
    expect(within(table).getByText('balance £8,250.00')).toBeInTheDocument()
    expect(within(table).getByText('FROM JOINT BILLS')).toBeInTheDocument()
  })

  it('renders statement text as text, never as markup', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ rows: [{ line: 2, posted_on: '2026-06-01', description: '<img src=x onerror=alert(1)>', amount_minor: 100, balance_minor: null, error: null }] }))
    show()
    await ready()
    expect(screen.getByText('<img src=x onerror=alert(1)>')).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
  })

  it('sets balance_owed from the kind of account', async () => {
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Card or loan' }))
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2))
    expect(sentMapping(1).balance_owed).toBe(true)
  })

  it('moves to another shape of amount and sends it', async () => {
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'One column' }))
    expect(await screen.findByLabelText('Amount')).toBeInTheDocument()
    expect(screen.queryByLabelText('Money in')).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('Amount'), 'Paid in')
    await waitFor(() => expect(sentMapping(vi.mocked(api.upload).mock.calls.length - 1).amount).toEqual({ signed: 'Paid in', flip: false }))
  })

  it('adds and removes a description column', async () => {
    show()
    await userEvent.click(await screen.findByRole('button', { name: '+ Add a column' }))
    await userEvent.selectOptions(screen.getByLabelText('Description, column 2'), 'Type')
    await waitFor(() => expect(sentMapping(vi.mocked(api.upload).mock.calls.length - 1).description).toEqual(['Description', 'Type']))
    await userEvent.click(screen.getByRole('button', { name: 'Remove column 2 of the description' }))
    await waitFor(() => expect(sentMapping(vi.mocked(api.upload).mock.calls.length - 1).description).toEqual(['Description']))
  })

  it('names the columns it left out', async () => {
    show()
    await ready()
    expect(screen.getByText('Type is not used. Add it if it helps you recognise payments.')).toBeInTheDocument()
  })
})

describe('Dates that could be either way', () => {
  const both = { both_ways: true, first: '2026-12-01', last: '2026-12-07', other_first: '2026-01-12', other_last: '2026-07-12' }

  it('offers day/month and month/day and says what the other reading would mean', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ check: ['date_order'], dates: both }))
    show()
    await ready()
    expect(screen.getByText('Every date here could be either way')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Day/month' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('1 to 7 December reads as 12 January to 12 July the other way.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Month/day' }))
    await waitFor(() => expect(sentMapping(vi.mocked(api.upload).mock.calls.length - 1).date_order).toBe('mdy'))
  })

  it('says the day/month order plainly when the dates settle it', async () => {
    show()
    await ready()
    expect(screen.getByText('Day/month: some dates go past the 12th.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Month/day' })).not.toBeInTheDocument()
  })
})

describe('the balance check, in words', () => {
  it('says every balance adds up', async () => {
    show()
    expect(await screen.findByText('Every balance adds up (211 rows)')).toBeInTheDocument()
    expect(screen.getByText('Each row’s amount moves the file’s own balance to the next one, so the columns are read right.')).toBeInTheDocument()
    expect(screen.getByText('Next time a bank’s file with these columns goes straight through.')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Which bank is this?'), 'Harbour')
    expect(screen.getByText('Next time a Harbour file with these columns goes straight through.')).toBeInTheDocument()
  })

  it('says how many rows do not add up, marks them and can still be saved', async () => {
    vi.mocked(api.upload).mockResolvedValue(
      preview({
        balance_check: { state: 'bad', checked: 211, bad: 12, bad_lines: [3] },
        rows: [
          { line: 2, posted_on: '2026-06-01', description: 'FIRST', amount_minor: 40000, balance_minor: 825000, error: null },
          { line: 3, posted_on: '2026-06-02', description: 'SECOND', amount_minor: 1842, balance_minor: 826842, error: null },
        ],
      }),
    )
    show()
    expect(await screen.findByText('12 rows do not add up: check the amount column')).toBeInTheDocument()
    expect(screen.getByText('balance £8,268.42 · does not add up')).toBeInTheDocument()
    expect(screen.getByText('balance £8,250.00')).toBeInTheDocument()
    expect(screen.getByText(/Balances from this file will not be recorded/)).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /12 do not add up/ })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Which bank is this?'), 'Harbour')
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeEnabled()
  })

  it('says one row, not 1 rows', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ row_count: 1, balance_check: { state: 'bad', checked: 1, bad: 1, bad_lines: [2] } }))
    show()
    expect(await screen.findByText('1 row does not add up: check the amount column')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '1 row, 1 does not add up' })).toBeInTheDocument()
  })

  it('says every balance adds up for a single row', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ row_count: 1, balance_check: { state: 'ok', checked: 1, bad: 0, bad_lines: [] } }))
    show()
    expect(await screen.findByText('Every balance adds up (1 row)')).toBeInTheDocument()
  })

  it('says plainly when the file has no running balance', async () => {
    vi.mocked(api.upload).mockResolvedValue(preview({ balance_check: { state: 'none', checked: 0, bad: 0, bad_lines: [] } }))
    show()
    expect(await screen.findByText('This file has no running balance')).toBeInTheDocument()
    expect(screen.getByText('So Njord cannot prove the reading. Check a few amounts against your bank before you save.')).toBeInTheDocument()
  })

  it('suggests counting a direction word as money out, and only on request', async () => {
    const dir: ImportMapping = { ...mapping, amount: { value: 'Value', direction: 'Type', out_words: ['DEBIT'] } }
    vi.mocked(api.upload)
      .mockResolvedValueOnce(preview({ mapping: dir, check: ['direction'], direction_values: ['DEBIT', 'CREDIT', 'DD'], balance_check: { state: 'bad', checked: 96, bad: 12, bad_lines: [2] } }))
      .mockResolvedValue(preview({ mapping: dir, direction_values: ['DEBIT', 'CREDIT', 'DD'] }))
    show()
    const fix = await screen.findByRole('button', { name: 'Count DD as money out' })
    expect(screen.queryByRole('button', { name: 'Count CREDIT as money out' })).not.toBeInTheDocument()
    expect(screen.getByText('Njord found DEBIT, CREDIT and DD in this column.')).toBeInTheDocument()
    expect(api.upload).toHaveBeenCalledTimes(1) // nothing is applied on its own
    await userEvent.click(fix)
    await waitFor(() => expect((sentMapping(vi.mocked(api.upload).mock.calls.length - 1).amount as { out_words: string[] }).out_words).toEqual(['DEBIT', 'DD']))
  })
})

describe('saving', () => {
  it('saves with the bank’s name and hands the format back', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(preview()).mockResolvedValueOnce(saved)
    const { onSaved } = show()
    await ready()
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeDisabled() // no bank yet
    await userEvent.type(screen.getByLabelText('Which bank is this?'), '  Harbour ')
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved))
    expect(api.upload).toHaveBeenLastCalledWith('/imports/formats', file, { mapping: expect.any(String), bank: 'Harbour' })
    expect(sentMapping(1)).toEqual(mapping)
  })

  it('says the bank is known already beside the bank’s name', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(preview()).mockRejectedValueOnce(new ApiError(409, "Njord already knows Harbour's CSV"))
    const { onSaved } = show()
    await ready()
    await userEvent.type(screen.getByLabelText('Which bank is this?'), 'Harbour')
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }))
    const alert = await screen.findByText("Njord already knows Harbour's CSV")
    expect(screen.getByLabelText('Which bank is this?')).toHaveAccessibleDescription(/Njord already knows Harbour's CSV/)
    expect(alert).toHaveAttribute('role', 'alert')
    expect(onSaved).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeEnabled() // you can try another name
  })

  it('shows the message when the columns cannot be saved', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(preview()).mockRejectedValueOnce(new ApiError(422, 'Pick a column for the date'))
    show()
    await ready()
    await userEvent.type(screen.getByLabelText('Which bank is this?'), 'Harbour')
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Pick a column for the date')
  })

  it('says when it cannot read the file at all', async () => {
    vi.mocked(api.upload).mockReset()
    vi.mocked(api.upload).mockRejectedValue(new ApiError(422, 'This is not a CSV'))
    show()
    expect(await screen.findByRole('alert')).toHaveTextContent('This is not a CSV')
  })

  it('blocks saving a reading that failed to refresh, and allows it again once it updates', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(preview()).mockRejectedValueOnce(new ApiError(422, 'Pick a column for the date')).mockResolvedValueOnce(preview())
    show()
    await ready()
    await userEvent.type(screen.getByLabelText('Which bank is this?'), 'Harbour')
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeEnabled()
    await userEvent.selectOptions(screen.getByLabelText('Date'), '')
    expect(await screen.findByText(/This reading is out of date/)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Pick a column for the date')
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeDisabled()
    await userEvent.selectOptions(screen.getByLabelText('Date'), 'Date')
    await waitFor(() => expect(screen.queryByText(/This reading is out of date/)).not.toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeEnabled()
  })

  it('closes with Cancel', async () => {
    const { onClose } = show()
    await ready()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalled()
  })
})
