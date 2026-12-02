import { screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { overviewFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import { ByPersonTile } from './ByPersonTile'

const people = ['Alex', 'Sam', 'Robin', 'Kim', 'Jo'].map((name, i) => ({ id: i + 1, name }))

describe('By person', () => {
  beforeEach(() => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/members') return people
      if (path === '/meta') return { is_demo: false, reporting_currency: 'GBP', version: '0.1.0' }
      if (path.startsWith('/close/status')) return {}
      const id = Number(/member:(\d+)/.exec(path)?.[1] ?? 0)
      return { ...overviewFixture, kpis: { ...overviewFixture.kpis, net_worth: id * 100_000, change_vs_previous_month: null } }
    })
  })

  it('lists every person, however many the household has', async () => {
    renderAt(<ByPersonTile members={people} start="2025-12-01" end="2026-12-01" />)
    const tile = await screen.findByRole('region', { name: 'By person' })
    const rows = await within(tile).findAllByRole('link')
    expect(rows.map((r) => r.getAttribute('href'))).toEqual(people.map((p) => `/?view=member:${p.id}`))
    expect(within(tile).getByRole('link', { name: /Jo/ })).toHaveTextContent('£5,000')
  })
})
