import { describe, expect, it } from 'vitest'
import { quote } from './HoldingCard'

describe('quote', () => {
  it('shows two decimals for a two-decimal currency, and more when the price has them', () => {
    expect(quote('42.12', 'USD')).toBe('$42.12')
    expect(quote('42', 'GBP')).toBe('£42.00')
    expect(quote('0.4125', 'GBP')).toBe('£0.4125')
  })

  it('does not multiply a zero-decimal currency by a hundred', () => {
    expect(quote('1234', 'JPY')).toBe('¥1,234')
    expect(quote('1234.5', 'JPY')).toBe('¥1,234.5')
  })
})
