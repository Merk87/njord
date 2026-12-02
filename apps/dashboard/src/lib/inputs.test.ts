import { describe, expect, it } from 'vitest'
import { fieldAttrs, sanitise } from './inputs'

describe('money', () => {
  it.each([
    ['1,234.50', '1,234.50'],
    ['abc12x3', '123'],
    ['£1,234.50', '1,234.50'],
    ['12.3.4', '12.34'],
    ['1.239', '1.23'],
    ['1e5', '15'],
    ['-5', '5'],
    ['5-5', '55'],
    ['1.2,3', '1.23'],
    ['  7 ', '7'],
  ])('GBP %s -> %s', (raw, clean) => {
    expect(sanitise('money', raw, { currency: 'GBP' })).toBe(clean)
  })
  it('keeps one leading minus only where negatives are legal', () => {
    expect(sanitise('money', '-5.5', { currency: 'GBP', negative: true })).toBe('-5.5')
    expect(sanitise('money', '--5-', { currency: 'GBP', negative: true })).toBe('-5')
    expect(sanitise('money', '5-', { currency: 'GBP', negative: true })).toBe('5')
  })
  it('follows the currency exponent', () => {
    expect(sanitise('money', '1000.55', { currency: 'JPY' })).toBe('100055')
    expect(sanitise('money', '1.23456', { currency: 'KWD' })).toBe('1.234')
  })
  it('caps the length', () => {
    expect(sanitise('money', '1'.repeat(50), {})).toHaveLength(20)
  })
})

describe('quantity, percent, rate, fx', () => {
  it('allows 6 decimals for shares and prices, no commas', () => {
    expect(sanitise('quantity', '1,000.1234567', {})).toBe('1000.123456')
  })
  it('limits ownership percentages to 3 digits and 2 decimals', () => {
    expect(sanitise('percent', '100.999', {})).toBe('100.99')
    expect(sanitise('percent', '1234', {})).toBe('123')
  })
  it('allows 4 decimals for rates and a minus for growth', () => {
    expect(sanitise('rate', '3.951234', {})).toBe('3.9512')
    expect(sanitise('rate', '-2.5', { negative: true })).toBe('-2.5')
    expect(sanitise('rate', '-2.5', {})).toBe('2.5')
  })
  it('allows 8 decimals for FX rates', () => {
    expect(sanitise('fx', '0.7912345678', {})).toBe('0.79123456')
  })
})

describe('integer, list, ticker, text', () => {
  it('keeps digits only, up to the given count', () => {
    expect(sanitise('integer', '1a2b3', { digits: 2 })).toBe('12')
    expect(sanitise('integer', '-4.5', {})).toBe('45')
  })
  it('percentage list keeps digits, points, commas and spaces', () => {
    expect(sanitise('percentList', '25, 25;x 50%', {})).toBe('25, 25 50')
  })
  it('ticker is upper case, letters digits . - and at most 12', () => {
    expect(sanitise('ticker', 'brk.b $!', {})).toBe('BRK.B')
    expect(sanitise('ticker', 'abcdefghijklmnop', {})).toHaveLength(12)
  })
  it('text strips control characters and cuts to maxLength', () => {
    expect(sanitise('text', 'a\u0000b\nc\td', { maxLength: 3 })).toBe('abc')
    expect(sanitise('text', 'Café – “quoted”', { maxLength: 80 })).toBe('Café – “quoted”')
  })
})

describe('fieldAttrs', () => {
  it('gives the right keyboard hints and limits', () => {
    expect(fieldAttrs('money', { currency: 'GBP' })).toMatchObject({ inputMode: 'decimal', maxLength: 20 })
    expect(fieldAttrs('money', { currency: 'JPY' }).inputMode).toBe('numeric')
    expect(fieldAttrs('integer', { digits: 2 })).toMatchObject({ inputMode: 'numeric', maxLength: 2 })
    expect(fieldAttrs('ticker', {})).toMatchObject({ maxLength: 12, autoCapitalize: 'characters' })
    expect(fieldAttrs('text', { maxLength: 80 }).maxLength).toBe(80)
  })
  it('patterns accept what sanitise produces', () => {
    const p = new RegExp(`^(?:${fieldAttrs('money', { currency: 'GBP', negative: true }).pattern})$`)
    expect(p.test('-1,234.5')).toBe(true)
    expect(p.test('1a')).toBe(false)
  })
})
