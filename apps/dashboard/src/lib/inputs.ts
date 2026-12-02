import type { ChangeEvent } from 'react'
import { exponentOf } from './money'

// One place that decides which characters each kind of field admits. Fields are sanitised as the
// user types or pastes, so an invalid character never appears. The server remains the real guard
// and validates again; this only stops obvious mistakes and sets the right mobile keyboard.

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
  commas: boolean
  minus: boolean
  length: number
}

function shapeOf(kind: Kind, o: Opts): Shape | null {
  switch (kind) {
    case 'money': {
      let decimals = 2
      try {
        decimals = exponentOf(o.currency ?? 'GBP')
      } catch {
        decimals = 2
      }
      return { decimals, commas: true, minus: !!o.negative, length: o.maxLength ?? MONEY_LENGTH }
    }
    case 'quantity':
      return { decimals: 6, commas: false, minus: false, length: o.maxLength ?? 30 }
    case 'percent': // ownership shares: basis points, so two decimals
      return { intDigits: 3, decimals: 2, commas: false, minus: false, length: o.maxLength ?? 6 }
    case 'rate': // interest and growth: parts per million, so four decimals
      return { intDigits: 3, decimals: 4, commas: false, minus: !!o.negative, length: o.maxLength ?? 9 }
    case 'fx':
      return { decimals: 8, commas: false, minus: false, length: o.maxLength ?? 30 }
    default:
      return null
  }
}

function decimalText(raw: string, s: Shape): string {
  let out = ''
  let point = false
  let digitsInInt = 0
  let digitsInFrac = 0
  const trimmed = raw.trimStart()
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i]
    if (ch === '-' && i === 0 && s.minus) out += ch
    else if (ch >= '0' && ch <= '9') {
      if (point) {
        if (digitsInFrac < s.decimals) {
          out += ch
          digitsInFrac += 1
        }
      } else if (s.intDigits === undefined || digitsInInt < s.intDigits) {
        out += ch
        digitsInInt += 1
      }
    } else if (ch === '.' && !point && s.decimals > 0) {
      point = true
      out += ch
    } else if (ch === ',' && s.commas && !point && digitsInInt > 0) out += ch
  }
  return out.slice(0, s.length)
}

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/g

export function sanitise(kind: Kind, raw: string, opts: Opts = {}): string {
  const shape = shapeOf(kind, opts)
  if (shape) return decimalText(raw, shape)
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
  const minus = shape?.minus ? '-?' : ''
  switch (kind) {
    case 'money': {
      const noPoint = shape!.decimals === 0
      return {
        inputMode: noPoint ? 'numeric' : 'decimal',
        pattern: noPoint ? `${minus}[0-9,]*` : `${minus}[0-9,]*\\.?[0-9]*`,
        maxLength: shape!.length,
        autoComplete: 'off',
      }
    }
    case 'quantity':
    case 'percent':
    case 'rate':
    case 'fx':
      return { inputMode: 'decimal', pattern: `${minus}[0-9]*\\.?[0-9]*`, maxLength: shape!.length, autoComplete: 'off' }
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
