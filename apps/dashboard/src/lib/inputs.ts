import type { ChangeEvent } from 'react'
import { exponentOf } from './money'

// One place that decides which characters each kind of field admits, and what a number field
// can read. Characters that can never be part of the value are dropped as the person types or
// pastes. A number that could be misread is kept as typed and `numberProblem` says why, the same
// rule as the server's `typed_number` (apps/core/njord/money.py), which remains the real guard.

export type Kind = 'money' | 'quantity' | 'percent' | 'rate' | 'integer' | 'fx' | 'percentList' | 'ticker' | 'text'

export interface Opts {
  currency?: string // money: sets the number of decimals (default GBP)
  negative?: boolean // money and rate: allow one leading minus
  digits?: number // integer: most digits
  maxLength?: number // text, and an override for the others
}

const MONEY_LENGTH = 20 // the smallest limit the server sets on a money field
const TICKER_LENGTH = 12
const LIST_LENGTH = 200

interface Shape {
  intDigits?: number
  decimals: number
  minus: boolean
  length: number
  currency?: string // money: named when it says how many decimals the currency has
}

function shapeOf(kind: Kind, o: Opts): Shape | null {
  switch (kind) {
    case 'money': {
      const currency = o.currency ?? 'GBP'
      let decimals = 2
      try {
        decimals = exponentOf(currency)
      } catch {
        decimals = 2
      }
      return { decimals, minus: !!o.negative, length: o.maxLength ?? MONEY_LENGTH, currency }
    }
    case 'quantity':
      return { decimals: 6, minus: false, length: o.maxLength ?? 30 }
    case 'percent': // ownership shares: basis points, so two decimals
      return { intDigits: 3, decimals: 2, minus: false, length: o.maxLength ?? 6 }
    case 'rate': // interest and growth: parts per million, so four decimals
      return { intDigits: 3, decimals: 4, minus: !!o.negative, length: o.maxLength ?? 9 }
    case 'fx':
      return { decimals: 8, minus: false, length: o.maxLength ?? 30 }
    default:
      return null
  }
}

// Spaces a person may group thousands with: plain, no-break, thin and narrow no-break.
const SPACES = /[\u00a0\u2009\u202f]/g

// Digits, points, commas and spaces stay, as typed: whether they make a number is for
// `numberProblem` to say. Anything else (letters, symbols, a stray minus) is dropped.
function numberText(raw: string, s: Shape): string {
  let out = ''
  const trimmed = raw.trimStart()
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i]
    if (ch === '-' && i === 0 && s.minus) out += ch
    else if ((ch >= '0' && ch <= '9') || ch === '.' || ch === ',' || ch === ' ' || /[\u00a0\u2009\u202f]/.test(ch)) out += ch
  }
  return out.slice(0, s.length)
}

// Why a number field cannot read what was typed, or null. Reads whatever can mean only one thing,
// as ISO 80000 allows: the decimal mark is a point, or a comma that cannot be a thousands
// separator ('45,67', as a phone set to Spanish types it); thousands are grouped in threes with a
// space or a comma. Refuses what could be read two ways ('45,123'), two points, a point before a
// comma, groups that are not threes, and more decimals or digits than the field takes.
export function numberProblem(kind: Kind, text: string, opts: Opts = {}): string | null {
  const shape = shapeOf(kind, opts)
  if (!shape) return null
  const typed = text.trim()
  let s = typed.replace(SPACES, ' ')
  if (s === '') return null
  if (s.startsWith('-') || s.startsWith('+')) s = s.slice(1).trimStart()
  if (!/^[0-9., ]+$/.test(s) || !/[0-9]/.test(s)) return 'Write a number, as in 1234.56'
  if ((s.match(/\./g) ?? []).length > 1) return 'Use a point only once, for the decimals; group thousands with a space, as in 1 234 567'
  const at = s.indexOf('.')
  let whole = at < 0 ? s : s.slice(0, at)
  let frac = at < 0 ? '' : s.slice(at + 1)
  let point = at >= 0
  if (/[, ]/.test(frac)) return 'Group thousands with a space, as in 1 234.56'
  let groups = whole.split(/[ ,]/)
  if (!point && groups.length > 1 && (whole.match(/,/g) ?? []).length === 1) {
    const last = groups[groups.length - 1]
    if (whole[whole.length - last.length - 1] === ',') {
      if (last.length === 3) {
        const before = groups.slice(0, -1).join('')
        return `${typed} could be ${before}${last} or ${before}.${last}. Write ${before}${last} for the whole number, or ${before}.${last} for the decimal`
      }
      // A comma that cannot be a thousands separator is the decimal mark.
      point = true
      frac = last
      groups = groups.slice(0, -1)
      whole = groups.join(' ')
    }
  }
  if (point && frac === '') return 'Write the decimals after the point, or leave the point out'
  if (whole === '') return `Write a 0 before the point: 0.${frac}`
  if (groups.length > 1 && (groups[0].length < 1 || groups[0].length > 3 || groups.slice(1).some((g) => g.length !== 3))) {
    return 'Group thousands in threes, as in 1 234 567'
  }
  if (frac.length > shape.decimals) {
    if (shape.currency) return shape.decimals === 0 ? `${shape.currency} amounts have no decimals` : `${shape.currency} amounts have at most ${shape.decimals} decimals`
    return shape.decimals === 0 ? 'No decimals here' : `At most ${shape.decimals} decimals`
  }
  if (shape.intDigits !== undefined && groups.join('').length > shape.intDigits) return `At most ${shape.intDigits} digits before the point`
  return null
}

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/g

export function sanitise(kind: Kind, raw: string, opts: Opts = {}): string {
  const shape = shapeOf(kind, opts)
  if (shape) return numberText(raw, shape)
  switch (kind) {
    case 'integer': {
      const digits = opts.digits ?? 3
      return raw.replace(/\D/g, '').slice(0, digits)
    }
    case 'percentList':
      return raw.replace(/[^0-9., ]/g, '').slice(0, opts.maxLength ?? LIST_LENGTH)
    case 'ticker':
      return raw.toUpperCase().replace(/[^A-Z0-9.-]/g, '').slice(0, opts.maxLength ?? TICKER_LENGTH)
    default:
      return raw.replace(CONTROL, '').slice(0, opts.maxLength ?? 200)
  }
}

export interface Attrs {
  inputMode?: 'decimal' | 'numeric' | 'text'
  pattern?: string
  maxLength: number
  autoCapitalize?: string
  autoComplete?: string
  spellCheck?: boolean
}

export function fieldAttrs(kind: Kind, opts: Opts = {}): Attrs {
  const shape = shapeOf(kind, opts)
  switch (kind) {
    // No pattern: numberProblem says what is wrong instead of the browser's "match the format".
    case 'money':
      return { inputMode: shape!.decimals === 0 ? 'numeric' : 'decimal', maxLength: shape!.length, autoComplete: 'off' }
    case 'quantity':
    case 'percent':
    case 'rate':
    case 'fx':
      return { inputMode: 'decimal', maxLength: shape!.length, autoComplete: 'off' }
    case 'integer': {
      const digits = opts.digits ?? 3
      return { inputMode: 'numeric', pattern: '[0-9]*', maxLength: digits, autoComplete: 'off' }
    }
    case 'percentList':
      return { inputMode: 'text', pattern: '[0-9., ]*', maxLength: opts.maxLength ?? LIST_LENGTH, autoComplete: 'off' }
    case 'ticker':
      return { inputMode: 'text', pattern: '[A-Z0-9.\\-]*', maxLength: opts.maxLength ?? TICKER_LENGTH, autoCapitalize: 'characters', autoComplete: 'off', spellCheck: false }
    default:
      return { maxLength: opts.maxLength ?? 200 }
  }
}

// Sanitise the value of a change event in place, keeping the caret just after the characters the
// user had typed before it. Handles typing and pasting alike (a paste fires the same event).
export function restrictEvent(kind: Kind, opts: Opts, e: ChangeEvent<HTMLInputElement>): string {
  const el = e.target
  const raw = el.value
  const clean = sanitise(kind, raw, opts)
  if (clean !== raw) {
    const caret = el.selectionStart ?? raw.length
    const next = Math.min(sanitise(kind, raw.slice(0, caret), opts).length, clean.length)
    el.value = clean
    try {
      el.setSelectionRange(next, next)
    } catch {
      // some input types do not support selection
    }
  }
  return clean
}
