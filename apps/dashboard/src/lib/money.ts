// Display formatting only. Amounts arrive from the API as integer minor units and are formatted
// with BigInt so large values never pass through floating-point division.

const EXPONENTS: Record<string, number> = {
  GBP: 2, USD: 2, EUR: 2, CHF: 2, CAD: 2, AUD: 2, NZD: 2, SEK: 2, NOK: 2, DKK: 2,
  PLN: 2, CZK: 2, HKD: 2, SGD: 2, AED: 2, JPY: 0, KWD: 3,
}

export function exponentOf(currency: string): number {
  const exponent = EXPONENTS[currency]
  if (exponent === undefined) throw new Error(`Unknown currency: ${currency}`)
  return exponent
}

const symbolCache = new Map<string, string>()
function symbolOf(currency: string): string {
  let symbol = symbolCache.get(currency)
  if (symbol === undefined) {
    const parts = new Intl.NumberFormat('en-US', { style: 'currency', currency }).formatToParts(0)
    symbol = parts.find((p) => p.type === 'currency')?.value ?? currency
    symbolCache.set(currency, symbol)
  }
  return symbol
}

const grouping = new Intl.NumberFormat('en-GB')

export function formatMinor(minor: number, currency: string, opts: { sign?: boolean } = {}): string {
  if (!Number.isInteger(minor)) throw new Error('Amounts must be whole minor units')
  const exponent = exponentOf(currency)
  const negative = minor < 0
  const abs = BigInt(Math.abs(minor))
  const scale = 10n ** BigInt(exponent)
  const whole = grouping.format(abs / scale)
  const fraction = exponent > 0 ? '.' + (abs % scale).toString().padStart(exponent, '0') : ''
  const sign = negative ? MINUS : opts.sign && minor !== 0 ? '+' : ''
  return `${sign}${symbolOf(currency)}${whole}${fraction}`
}

// Money out and negative balances use the true minus sign (U+2212), not a hyphen.
export const MINUS = '\u2212'

// Tiles, charts and hero figures: whole units, halves rounded away from zero. Lists keep pence.
export function formatWhole(minor: number, currency: string, opts: { sign?: boolean } = {}): string {
  if (!Number.isInteger(minor)) throw new Error('Amounts must be whole minor units')
  const scale = 10n ** BigInt(exponentOf(currency))
  const abs = BigInt(Math.abs(minor))
  const units = (abs + scale / 2n) / scale
  const negative = minor < 0 && units > 0n
  const sign = negative ? MINUS : opts.sign && units > 0n ? '+' : ''
  return `${sign}${symbolOf(currency)}${grouping.format(units)}`
}

// Axis labels only (never used for calculations).
// Keeps up to two decimals, so ticks a fraction apart (a share price moving by pennies) stay distinct.
export function formatAxis(minor: number): string {
  return new Intl.NumberFormat('en-GB', { notation: 'compact', maximumFractionDigits: 2 }).format(minor / 100)
}

export const CURRENCIES = Object.keys(EXPONENTS)

// Plain decimal text for sending an existing amount back to the API ("650.00"), via BigInt.
export function plainAmount(minor: number, currency: string): string {
  const exponent = exponentOf(currency)
  const abs = BigInt(Math.abs(minor))
  const scale = 10n ** BigInt(exponent)
  const whole = (abs / scale).toString()
  const fraction = exponent > 0 ? '.' + (abs % scale).toString().padStart(exponent, '0') : ''
  return `${minor < 0 ? '-' : ''}${whole}${fraction}`
}
