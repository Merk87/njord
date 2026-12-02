import { act, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ThemeProvider } from '../../theme'
import type { SeriesPoint } from '../../types'
import { MemoryRouter } from 'react-router-dom'
import { NetWorthTile } from '../../pages/overview/NetWorthTile'
import { overviewFixture } from '../../test-fixtures'
import { dataQualityNote, qualityBands } from './common'

const pt = (date: string, over: Partial<SeriesPoint> = {}): SeriesPoint => ({
  date, assets: 1000, liabilities: 0, net_worth: 1000, estimated: false, partial: false, ...over,
})

describe('data quality of a series', () => {
  it('groups consecutive points of the same kind into bands that reach the next real point', () => {
    const series = [
      pt('2026-01-01', { partial: true }),
      pt('2026-01-31', { partial: true }),
      pt('2026-02-28', { estimated: true }),
      pt('2026-03-31', { estimated: true }),
      pt('2026-04-30'),
    ]
    expect(qualityBands(series)).toEqual([
      { from: '2026-01-01', to: '2026-02-28', kind: 'incomplete' },
      { from: '2026-02-28', to: '2026-04-30', kind: 'estimated' },
    ])
  })

  it('has no bands and no note when everything is real and complete', () => {
    const series = [pt('2026-01-31'), pt('2026-02-28')]
    expect(qualityBands(series)).toEqual([])
    expect(dataQualityNote(series)).toBeNull()
  })

  it('says what the shading means, naming the first month that is fully real', () => {
    const series = [pt('2026-01-31', { estimated: true }), pt('2026-02-28')]
    expect(dataQualityNote(series)).toMatch(/Estimated until 31 Jan 2026/)
    expect(dataQualityNote([pt('2026-01-31', { partial: true }), pt('2026-02-28')])).toMatch(/Incomplete until 31 Jan 2026/)
  })

  it('says how much of the value is reconstructed and which accounts it comes from', () => {
    const series = [pt('2026-01-31', { estimated: true, estimated_bp: 5500 }), pt('2026-02-28', { estimated: true, estimated_bp: 7800 }), pt('2026-03-31')]
    const note = dataQualityNote(series, undefined, ['Pension Alex', '12 Example Road'])
    expect(note).toMatch(/up to 78% of the value/)
    expect(note).toMatch(/2 accounts only have a start value and the latest balance/)
    expect(note).toMatch(/Pension Alex, 12 Example Road/)
  })

  it('the net worth hero says which months are estimated, in words and in its table', async () => {
    const data = { ...overviewFixture, series: [pt('2026-01-31', { estimated: true }), pt('2026-02-28')] }
    render(<ThemeProvider><MemoryRouter><NetWorthTile data={data} chart="net" range="1Y" onChart={() => {}} onRange={() => {}} /></MemoryRouter></ThemeProvider>)
    expect(screen.getByText(/Estimated until 31 Jan 2026/)).toBeInTheDocument()
    act(() => screen.getByRole('button', { name: 'View as table' }).click())
    expect(await screen.findByRole('columnheader', { name: 'Data' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'estimated' })).toBeInTheDocument()
  })
})
