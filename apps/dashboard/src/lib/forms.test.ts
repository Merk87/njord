import { describe, expect, it } from 'vitest'
import { isValidAmount } from './amount'
import { parsePercent, sharesTotal, evenShares } from './shares'

describe('isValidAmount mirrors the server rules', () => {
  it.each(['1234.50', '£1,234.50', '(500.00)', '-0.01', '+5', '0', '10,000'])('accepts %s', (t) => {
    expect(isValidAmount(t, 'GBP')).toBe(true)
  })
  it.each(['', 'abc', '1.234', '12,34.00', '1e3', '--5', '1.2.3'])('rejects %s for GBP', (t) => {
    expect(isValidAmount(t, 'GBP')).toBe(false)
  })
  it('uses the currency exponent', () => {
    expect(isValidAmount('1000', 'JPY')).toBe(true)
    expect(isValidAmount('10.5', 'JPY')).toBe(false)
    expect(isValidAmount('1.234', 'KWD')).toBe(true)
  })
})

describe('percent shares are exact basis points', () => {
  it.each([
    ['60', 6000], ['33.34', 3334], ['0.01', 1], ['100', 10000], ['12.5', 1250], ['0', 0], [' 50 ', 5000],
  ])('parses %s', (text, bp) => {
    expect(parsePercent(text)).toBe(bp)
  })
  it.each(['', 'x', '-1', '100.01', '1.234', '1e1'])('rejects %s', (text) => {
    expect(parsePercent(text)).toBeNull()
  })
  it('totals shares and flags invalid entries', () => {
    expect(sharesTotal(['60', '40'])).toBe(10000)
    expect(sharesTotal(['60', '39.99'])).toBe(9999)
    expect(sharesTotal(['60', 'oops'])).toBeNull()
    expect(sharesTotal(['', '100'])).toBe(10000) // blank means "not an owner"
  })
  it('splits evenly with the remainder to the first owners', () => {
    expect(evenShares(2)).toEqual(['50', '50'])
    expect(evenShares(3)).toEqual(['33.34', '33.33', '33.33'])
  })
})
