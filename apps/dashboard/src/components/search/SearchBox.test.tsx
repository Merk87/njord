import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import { SearchBox } from './SearchBox'

const result = {
  accounts: [{ id: 6, label: 'Alex Cash ISA', detail: 'Harbour Savings' }],
  payees: [{ id: 'Harbour Savings', label: 'Harbour Savings' }],
  categories: [{ id: 'Food', label: 'Food' }],
  pages: [{ id: '/flow', label: 'Money flow' }],
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => (path.startsWith('/search') ? result : path === '/members' ? [] : {}))
})

describe('SearchBox', () => {
  it('searches accounts, payees, categories and pages, each result a link', async () => {
    renderAt(<SearchBox placeholder="Search" />, '/')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Ask a question' }), 'har{Enter}')
    expect(api.get).toHaveBeenCalledWith('/search?q=har')
    const results = await screen.findByRole('region', { name: 'Results for har' })
    expect(within(results).getByRole('status')).toHaveTextContent('4 matches for “har”')
    expect(within(results).getByRole('link', { name: /Alex Cash ISA/ })).toHaveAttribute('href', '/accounts/6')
    expect(within(results).getByRole('link', { name: 'Harbour Savings' })).toHaveAttribute('href', '/transactions?q=Harbour%20Savings')
    expect(within(results).getByRole('link', { name: 'Food' })).toHaveAttribute('href', '/transactions?category=Food')
    expect(within(results).getByRole('link', { name: 'Money flow' })).toHaveAttribute('href', '/flow')
  })

  it('says when nothing matches, and closes', async () => {
    vi.mocked(api.get).mockResolvedValue({ accounts: [], payees: [], categories: [], pages: [] })
    renderAt(<SearchBox placeholder="Search" />, '/')
    await userEvent.type(screen.getByRole('searchbox'), 'zzz{Enter}')
    expect(await screen.findByText('Nothing matches “zzz”.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('region', { name: /Results/ })).not.toBeInTheDocument()
  })

  it('goes straight to a shortcut such as closing the month', async () => {
    const page = renderAt(<SearchBox placeholder="Search" suggestions={['Close November']} shortcuts={{ 'close november': '/inbox' }} />, '/')
    await userEvent.click(screen.getByRole('button', { name: 'Close November' }))
    expect(page.location()).toBe('/inbox')
    expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining('/search'))
  })

  it('shows a failure instead of an empty list', async () => {
    vi.mocked(api.get).mockRejectedValue(new ApiError(500, 'Search is not available'))
    renderAt(<SearchBox placeholder="Search" />, '/')
    await userEvent.type(screen.getByRole('searchbox'), 'x{Enter}')
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Search is not available'))
  })
})
