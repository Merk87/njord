// Ownership shares are typed as percentages and sent as integer basis points (10000 = 100%).
// All arithmetic is on integers; nothing is rounded.

const PERCENT = /^(\d{1,3})(?:\.(\d{1,2}))?$/

export function parsePercent(text: string): number | null {
  const match = PERCENT.exec(text.trim())
  if (!match) return null
  const bp = Number(match[1]) * 100 + Number((match[2] ?? '').padEnd(2, '0'))
  return bp > 10000 ? null : bp
}

// Blank means "not an owner". Any other unparseable entry makes the total unknown (null).
export function sharesTotal(texts: string[]): number | null {
  let total = 0
  for (const text of texts) {
    if (text.trim() === '') continue
    const bp = parsePercent(text)
    if (bp === null) return null
    total += bp
  }
  return total
}

export function bpToPercent(bp: number): string {
  const whole = Math.floor(bp / 100)
  const frac = String(bp % 100).padStart(2, '0').replace(/0+$/, '')
  return frac ? `${whole}.${frac}` : `${whole}`
}

export function evenShares(n: number): string[] {
  const base = Math.floor(10000 / n)
  const extra = 10000 % n
  return Array.from({ length: n }, (_, i) => bpToPercent(base + (i < extra ? 1 : 0)))
}

export function formatTotal(bp: number): string {
  return `${Math.floor(bp / 100)}.${String(bp % 100).padStart(2, '0')}%`
}
