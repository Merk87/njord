import { describe, expect, it } from 'vitest'
import { byOrder } from './common'

describe('tooltip order', () => {
  it('lists series in the order given, whatever order the chart drew them in', () => {
    const sorter = byOrder(['Net worth', 'Assets', 'Liabilities'])
    const items = [{ name: 'Liabilities' }, { name: 'Net worth' }, { name: 'Assets' }]
    expect(items.sort((a, b) => sorter(a) - sorter(b)).map((i) => i.name)).toEqual(['Net worth', 'Assets', 'Liabilities'])
  })

  it('puts a series it does not know after the ones it does', () => {
    const sorter = byOrder(['A', 'B'])
    expect(sorter({ name: 'Z' })).toBeGreaterThan(sorter({ name: 'B' }))
  })
})

