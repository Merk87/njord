import { dayMonth } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import { accountTypeName } from '../../lib/labels'
import type { InboxFile, InboxProposal, InboxTarget } from '../../types'

// What a file card says, worked out from what the server found. The same cards are the start
// page's and the Inbox's step 1; this is the one place that decides which state a file is in.

export type CardState = 'reading' | 'ready' | 'review' | 'unread' | 'whose' | 'new-account' | 'pick-account' | 'unknown-csv' | 'which-bank' | 'left-out' | 'imported' | 'undone'

// One card per account a file holds (a file with an error or no account has one card of its own).
export interface CardEntry {
  file: InboxFile
  target: InboxTarget | null
  first: boolean
}
export interface Card {
  entry: CardEntry
  state: CardState
}

export function entriesOf(files: InboxFile[]): CardEntry[] {
  return files.flatMap((file): CardEntry[] =>
    file.error || file.targets.length === 0 || file.format_needed ? [{ file, target: null, first: true }] : file.targets.map((target, i) => ({ file, target, first: i === 0 })),
  )
}

// A part that could be more than one account: Njord asks, and its file waits for the answer.
export const asksWhose = (t: InboxTarget) => !t.error && t.account_id === null && (t.possible_account_ids?.length ?? 0) > 0

// A file with several parts names each one in the file's own words (its account wording, or the
// currency), so two questions about one file are never alike.
export const partOf = (file: InboxFile, t: InboxTarget) => (file.targets.length > 1 ? t.file_account : null)
export const partLine = (part: string) => `Part of this file: ${part}`
// What a part's controls call it, where the file name alone would be the same for every part.
export const partName = (file: InboxFile, t: InboxTarget) => [file.name, partOf(file, t)].filter(Boolean).join(', ')

export const WHOSE_TITLE = 'Whose statement is this?'
export const WHOSE_LINE = 'Njord cannot tell from the file, so this part waits until you choose.'

export function stateOf({ file, target }: CardEntry, picked: string[], undone: number[], unread: Record<string, number> = {}): CardState {
  // A CSV Njord cannot read yet is a question, whatever else the server said about it.
  if (file.format_needed && !target) return file.format_needed.banks.length > 1 ? 'which-bank' : 'unknown-csv'
  if (file.error || !target) return 'left-out'
  const result = target.result
  if (result) {
    if (result.status !== 'imported') return 'left-out'
    return typeof result.batch_id === 'number' && undone.includes(result.batch_id) ? 'undone' : 'imported'
  }
  // Another account was asked for and could not be read: it is the person's to retry or give up.
  if (unread[target.key] !== undefined) return 'unread'
  if (target.error) return 'left-out'
  if (asksWhose(target)) return 'whose'
  if (target.account_id === null) return target.proposal ? 'new-account' : 'pick-account'
  const s = target.summary
  if (!s.can_commit || (s.new ?? 0) === 0) return 'left-out'
  // A warning (it looks like a copy of what is already in) is for the person to wave through.
  return picked.includes(file.name) || (s.warnings ?? []).length === 0 ? 'ready' : 'review'
}

export const cardsOf = (files: InboxFile[], picked: string[], undone: number[], unread: Record<string, number> = {}): Card[] =>
  entriesOf(files).map((entry) => ({ entry, state: stateOf(entry, picked, undone, unread) }))

// Cards that stand in the way of an import. Files left out never do.
export const needsAnswer = (state: CardState) => state === 'review' || state === 'unread' || state === 'whose' || state === 'new-account' || state === 'pick-account' || state === 'unknown-csv' || state === 'which-bank'

export function tally(cards: Card[]) {
  return {
    ready: cards.filter((c) => c.state === 'ready').length,
    needYou: cards.filter((c) => needsAnswer(c.state)).length,
    leftOut: cards.filter((c) => c.state === 'left-out').length,
  }
}

export const kindOf = (name: string) => (/\.pdf$/i.test(name) ? 'PDF' : /\.csv$/i.test(name) ? 'CSV' : 'File')

export function period(t: InboxTarget): string {
  const s = t.summary
  if (s.period_start && s.period_end) {
    const a = dayMonth(s.period_start)
    const b = dayMonth(s.period_end)
    return a.split(' ')[1] === b.split(' ')[1] ? `${a.split(' ')[0]} to ${b}` : `${a} to ${b}`
  }
  return '' // a CSV export has no period of its own; its detail, when it has one, is why it is left out
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

// Why a card is left out, in a sentence: an account's own error, nothing new, what stopped the
// import, rows that cannot be read (the server's detail names the first). Never a raw status.
export function leftOutLine(t: InboxTarget): string | null {
  const s = t.summary
  const r = t.result
  if (r?.status === 'nothing new' || (!r && !t.error && (s.new ?? 0) === 0 && s.can_commit)) return 'Nothing new: everything in this file is already in.'
  const unreadable = (s.error ?? 0) > 0 && !/mortgage/i.test(t.kind) && s.detail ? s.detail : null
  const why = t.error ?? (r?.message || null) ?? unreadable ?? (s.warnings ?? [])[0] ?? null
  return why ? sentence(why) : null
}
export const sourceLine = (t: InboxTarget, file: string) => [t.kind, period(t)].filter(Boolean).join(', ') + `. ${file}`

export function endsLine(t: InboxTarget): { text: string; ok: boolean | null } | null {
  const s = t.summary
  if (s.end_minor === undefined || s.end_minor === null || !s.currency) return null
  const base = `Ends at ${formatMinor(s.end_minor, s.currency)}`
  if (s.matches === true) return { text: `${base}, matches the statement`, ok: true }
  if (s.matches === false) return { text: `${base}, does not match the statement`, ok: false }
  return { text: base, ok: null }
}

export const proposalDetail = (p: InboxProposal) => `${p.currency} · ${accountTypeName(p.type)}`
export const proposalLine = (p: InboxProposal) => `New account: ${p.name} · ${proposalDetail(p)}`
