import { describe, expect, it } from 'vitest'
import { exponentOf, formatMinor, formatWhole } from './money'

describe('formatMinor', () => {
  it('formats pounds with grouping and two decimals', () => {
    expect(formatMinor(123456, 'GBP')).toBe('£1,234.56')
    expect(formatMinor(0, 'GBP')).toBe('£0.00')
  })
  it('puts a true minus sign (U+2212) before the symbol', () => {
    expect(formatMinor(-5, 'GBP')).toBe('\u2212£0.05')
    expect(formatMinor(-123456, 'USD')).toBe('\u2212$1,234.56')
  })
  it('optionally shows an explicit plus sign', () => {
    expect(formatMinor(230101, 'GBP', { sign: true })).toBe('+£2,301.01')
    expect(formatMinor(0, 'GBP', { sign: true })).toBe('£0.00')
  })
  it('respects zero-decimal and three-decimal currencies', () => {
    expect(formatMinor(1000, 'JPY')).toBe('¥1,000')
    expect(exponentOf('JPY')).toBe(0)
    expect(exponentOf('KWD')).toBe(3)
  })
  it('does not lose digits at the largest safe integer', () => {
    expect(formatMinor(Number.MAX_SAFE_INTEGER, 'GBP')).toBe('£90,071,992,547,409.91')
  })
  it('rejects non-integer input rather than rounding silently', () => {
    expect(() => formatMinor(1.5, 'GBP')).toThrow()
  })
  it('throws for unknown currencies', () => {
    expect(() => formatMinor(1, 'ZZZ')).toThrow()
  })
})

describe('formatWhole', () => {
  it('rounds to whole pounds for tiles and charts, halves away from zero', () => {
    expect(formatWhole(49407950, 'GBP')).toBe('£494,080')
    expect(formatWhole(49407949, 'GBP')).toBe('£494,079')
    expect(formatWhole(-150, 'GBP')).toBe('\u2212£2')
    expect(formatWhole(-149, 'GBP')).toBe('\u2212£1')
  })
  it('signs a change when asked, and never shows minus zero', () => {
    expect(formatWhole(116800, 'GBP', { sign: true })).toBe('+£1,168')
    expect(formatWhole(-40, 'GBP', { sign: true })).toBe('£0')
    expect(formatWhole(0, 'GBP', { sign: true })).toBe('£0')
  })
  it('leaves zero-decimal currencies alone', () => {
    expect(formatWhole(1000, 'JPY')).toBe('¥1,000')
  })
})
