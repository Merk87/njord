const parse = (iso: string) => new Date(`${iso}T00:00:00Z`)
const short = new Intl.DateTimeFormat('en-GB', { month: 'short', year: '2-digit', timeZone: 'UTC' })
const long = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

const dayMonthFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
export const dayMonth = (iso: string) => dayMonthFormat.format(parse(iso))
const monthYearFormat = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' })
export const monthYear = (iso: string) => monthYearFormat.format(parse(iso))
const dayMonthLongFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', timeZone: 'UTC' })
export const dayMonthLong = (iso: string) => dayMonthLongFormat.format(parse(iso.slice(0, 10)))
const monthFormat = new Intl.DateTimeFormat('en-GB', { month: 'long', timeZone: 'UTC' })
export const monthName = (iso: string) => monthFormat.format(parse(iso.slice(0, 10)))
const monthShortYearFormat = new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' })
export const monthShortYear = (iso: string) => monthShortYearFormat.format(parse(iso.slice(0, 10)))

// Months as "YYYY-MM": the one before or after, the last day of one, and the one a date is in.
export function addMonths(month: string, n: number): string {
  const [y, m] = month.split('-').map(Number)
  const index = y * 12 + (m - 1) + n
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}
export function monthEnd(month: string): string {
  const [y, m] = month.split('-').map(Number)
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return `${month}-${String(last).padStart(2, '0')}`
}
export const monthOf = (iso: string) => iso.slice(0, 7)

export const shortDate = (iso: string) => short.format(parse(iso))
export const longDate = (iso: string) => long.format(parse(iso))

export function isoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function monthsBefore(end: Date, months: number): Date {
  const d = new Date(end.getFullYear(), end.getMonth() - months, 1)
  const lastDay = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()
  d.setDate(Math.min(end.getDate(), lastDay))
  return d
}
