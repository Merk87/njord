import { describe, expect, it } from 'vitest'
import { fieldAttrs, numberProblem, sanitise } from './inputs'

// Fields drop only characters that can never be part of the number. What could be misread is
// kept as typed and the field says why, never changed behind the person's back.
describe('money', () => {
  it.each([
    ['1,234.50', '1,234.50'],
    ['abc12x3', '123'],
    ['£1,234.50', '1,234.50'],
    ['12.3.4', '12.3.4'],
    ['1.239', '1.239'],
    ['1e5', '15'],
    ['-5', '5'],
    ['5-5', '55'],
    ['1.2,3', '1.2,3'],
    ['1 500', '1 500'],
    ['  7', '7'],
  ])('GBP %s -> %s', (raw, clean) => {
    expect(sanitise('money', raw, { currency: 'GBP' })).toBe(clean)
  })
  it('keeps one leading minus only where negatives are legal', () => {
    expect(sanitise('money', '-5.5', { currency: 'GBP', negative: true })).toBe('-5.5')
    expect(sanitise('money', '--5-', { currency: 'GBP', negative: true })).toBe('-5')
    expect(sanitise('money', '5-', { currency: 'GBP', negative: true })).toBe('5')
  })
  it('caps the length', () => {
    expect(sanitise('money', '1'.repeat(50), {})).toHaveLength(20)
  })
  it('says when an amount has more decimals than its currency', () => {
    expect(numberProblem('money', '1.239', { currency: 'GBP' })).toBe('GBP amounts have at most 2 decimals')
    expect(numberProblem('money', '1000.5', { currency: 'JPY' })).toBe('JPY amounts have no decimals')
    expect(numberProblem('money', '1.234', { currency: 'KWD' })).toBeNull()
  })
})

describe('quantity, percent, rate, fx keep what is typed', () => {
  it('keeps commas, spaces and every decimal for the check to judge', () => {
    expect(sanitise('quantity', '1,000.1234567', {})).toBe('1,000.1234567')
    expect(sanitise('quantity', '45,67', {})).toBe('45,67')
    expect(numberProblem('quantity', '45,67', {})).toBeNull() // a decimal comma, as a phone set to Spanish types it
    expect(sanitise('percent', '1234', {})).toBe('1234')
    expect(sanitise('rate', '-2.5', { negative: true })).toBe('-2.5')
    expect(sanitise('rate', '-2.5', {})).toBe('2.5')
  })
  it('says how many decimals and digits each takes', () => {
    expect(numberProblem('quantity', '1000.1234567', {})).toBe('At most 6 decimals')
    expect(numberProblem('percent', '100.999', {})).toBe('At most 2 decimals')
    expect(numberProblem('percent', '1234', {})).toBe('At most 3 digits before the point')
    expect(numberProblem('rate', '3.951234', {})).toBe('At most 4 decimals')
    expect(numberProblem('fx', '0.7912345678', {})).toBe('At most 8 decimals')
  })
})

// The same rule as the server's typed_number (apps/core/njord/money.py).
describe('numberProblem', () => {
  it.each(['1500', '1500.5', '1 500', '1 500.50', '1\u00a0500', '1,500.50', '12,345,678', '0.5', '', '  42 ', '45,67', '1 500,50', '0,1234'])('reads %s', (text) => {
    expect(numberProblem('quantity', text, {})).toBeNull()
  })
  it.each([
    ['45,123', '45,123 could be 45123 or 45.123. Write 45123 for the whole number, or 45.123 for the decimal'],
    ['1 234,567', '1 234,567 could be 1234567 or 1234.567. Write 1234567 for the whole number, or 1234.567 for the decimal'],
    ['1.234.567', 'Use a point only once, for the decimals; group thousands with a space, as in 1 234 567'],
    ['1.234,56', 'Group thousands with a space, as in 1 234.56'],
    ['12,345,67', 'Group thousands in threes, as in 1 234 567'],
    ['12 34', 'Group thousands in threes, as in 1 234 567'],
    ['1,50,000', 'Group thousands in threes, as in 1 234 567'],
    ['5.', 'Write the decimals after the point, or leave the point out'],
    ['.5', 'Write a 0 before the point: 0.5'],
  ])('refuses %s and says why', (text, reason) => {
    expect(numberProblem('quantity', text, {})).toBe(reason)
  })
  it('has nothing to say about fields that are not numbers', () => {
    expect(numberProblem('ticker', '45,123', {})).toBeNull()
    expect(numberProblem('percentList', '25, 25, 50', {})).toBeNull()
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
  it('gives number fields no pattern: the check says what is wrong instead', () => {
    expect(fieldAttrs('money', { currency: 'GBP' }).pattern).toBeUndefined()
    expect(fieldAttrs('quantity', {}).pattern).toBeUndefined()
  })
})
