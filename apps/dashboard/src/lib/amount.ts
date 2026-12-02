import { exponentOf } from './money'

const PATTERN = /^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.(\d+))?$/

// Mirrors the server's parse_amount so mistakes are caught before a request is sent.
// The server remains the authority and validates again.
export function isValidAmount(text: string, currency: string): boolean {
  let s = text.trim()
  if (s.startsWith('(') && s.endsWith(')')) s = s.slice(1, -1)
  s = s.replace(/[£$€¥\s ]/g, '')
  const match = PATTERN.exec(s)
  if (!match) return false
  try {
    return (match[4] ?? '').length <= exponentOf(currency)
  } catch {
    return false
  }
}
