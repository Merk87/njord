import { useEffect, useState } from 'react'
import { api, errorText } from '../../api/client'
import type { InboxFile, InboxResult, InboxTarget } from '../../types'
import { loadStatements, saveStatements, type StatementsState } from './store'


// A file is ticked for import when at least one of its accounts is ready (recognised, clean, new,
// not suspicious) and none needs an answer. Accounts with nothing new, or that cannot be read, are
// left out and do not hold the file back: the server imports each account on its own. This is the
// same reading the file cards give (components/imports/fileCards.ts).
export function readyByDefault(file: InboxFile): boolean {
  if (file.error || file.format_needed || file.targets.length === 0) return false
  const leftOut = (t: InboxTarget) => !!t.error || (t.account_id !== null && (!t.summary.can_commit || (t.summary.new ?? 0) === 0))
  const ready = (t: InboxTarget) => !leftOut(t) && t.account_id !== null && (t.summary.warnings ?? []).length === 0
  return file.targets.some(ready) && file.targets.every((t) => ready(t) || leftOut(t))
}

const isBalanceKind = (t: InboxTarget) => /mortgage/i.test(t.kind)
// What a target adds: transactions, and balance records (a mortgage statement adds balances).
export function adds(t: InboxTarget): { transactions: number; balances: number } {
  if (isBalanceKind(t)) return { transactions: 0, balances: t.summary.balances_new ?? t.summary.new ?? 0 }
  return { transactions: t.summary.new ?? 0, balances: t.summary.balances_new ?? 0 }
}
export function totals(files: InboxFile[]) {
  let transactions = 0
  let balances = 0
  for (const f of files) for (const t of f.targets) {
    const a = adds(t)
    transactions += a.transactions
    balances += a.balances
  }
  return { transactions, balances }
}
// What one imported target put in, as the import says: payments and the balances it recorded (a
// mortgage statement's count is balances). Undoing it removes exactly these.
export function addedByTarget(t: InboxTarget): { transactions: number; balances: number } {
  if (t.result?.status !== 'imported') return { transactions: 0, balances: 0 }
  if (isBalanceKind(t)) return { transactions: 0, balances: t.result.balances ?? t.result.added }
  return { transactions: t.result.added, balances: t.result.balances ?? t.summary.balances_new ?? 0 }
}
export function addedBy(result: InboxResult, undone: number[] = []) {
  let transactions = 0
  let balances = 0
  for (const f of result.files) for (const t of f.targets) {
    if (typeof t.result?.batch_id === 'number' && undone.includes(t.result.batch_id)) continue
    const a = addedByTarget(t)
    transactions += a.transactions
    balances += a.balances
  }
  return { transactions, balances }
}

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
export const importLabel = (n: { transactions: number; balances: number }) =>
  [n.transactions > 0 || n.balances === 0 ? plural(n.transactions, 'transaction') : null, n.balances > 0 ? plural(n.balances, 'balance') : null].filter(Boolean).join(' and ')

// Steps 1 and 2 share one set of files: what was added, which account each is, what would be
// imported, and the result. Kept for the session per month.
export function useStatements(month: string, onImported: () => void) {
  const [state, setState] = useState<StatementsState>(() => loadStatements(month))
  const [busy, setBusy] = useState(false)
  const [importing, setImporting] = useState(false) // the import itself, as against reading files
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setState(loadStatements(month)), [month])
  const update = (next: StatementsState) => {
    saveStatements(month, next)
    setState(next)
  }

  // The bank chosen for a file is sent only for files that have one (and only when there is one).
  const formField = (formats: Record<string, number>, names: string[]): Record<string, string> => {
    const own = Object.fromEntries(Object.entries(formats).filter(([name]) => names.includes(name)))
    return Object.keys(own).length > 0 ? { formats: JSON.stringify(own) } : {}
  }

  async function preview(files: File[], assign: Record<string, number>, keepPicks: string[] | null, formats: Record<string, number> = state.formats) {
    setBusy(true)
    setError(null)
    try {
      const out = await api.uploadMany<InboxResult>('/inbox/preview', files, { assignments: JSON.stringify(assign), ...formField(formats, files.map((f) => f.name)) })
      const picked = out.files.filter((f) => (keepPicks?.includes(f.name) ?? false) || readyByDefault(f)).map((f) => f.name)
      update({ files, assign, formats, preview: out, picked, committed: null, undone: [] })
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  // New files join the ones already added (a file with the same name replaces the old one). Once
  // an import is done its files are done with: only what is added now is read.
  const add = (list: File[]) => {
    const names = new Set(list.map((f) => f.name))
    const imported = new Set((state.committed?.files ?? []).filter((f) => f.targets.some((t) => t.result?.status === 'imported')).map((f) => f.name))
    const held = state.files.filter((f) => !names.has(f.name) && !imported.has(f.name))
    // A file that replaces another of the same name is a different file: what was answered for the
    // old one (waved through, which bank, which account) is asked again.
    const same = (key: string) => [...names].some((n) => key.startsWith(`${n}::`))
    const assign = Object.fromEntries(Object.entries(state.assign).filter(([key]) => !same(key)))
    const formats = Object.fromEntries(Object.entries(state.formats).filter(([name]) => !names.has(name)))
    void preview([...held, ...list], assign, state.picked.filter((n) => !names.has(n)), formats)
  }
  const remove = (name: string) => {
    const files = state.files.filter((f) => f.name !== name)
    const formats = Object.fromEntries(Object.entries(state.formats).filter(([n]) => n !== name))
    if (files.length === 0) update({ ...state, files, formats, preview: null, picked: [], committed: null, undone: [] })
    else void preview(files, state.assign, state.picked, formats)
  }
  const assignTo = (target: InboxTarget, accountId: number) => void preview(state.files, { ...state.assign, [target.key]: accountId }, state.picked)
  // "Which bank is this?": the file is read again as that bank's CSV.
  const chooseBank = (name: string, formatId: number) => void preview(state.files, state.assign, state.picked, { ...state.formats, [name]: formatId })
  // A bank's columns were just saved: read everything again.
  const reread = () => void preview(state.files, state.assign, state.picked)
  const pick = (name: string, on: boolean) => update({ ...state, picked: on ? [...new Set([...state.picked, name])] : state.picked.filter((n) => n !== name) })

  // Kept with the result, so coming back to the month does not offer Undo again.
  const markUndone = (batchId: number) => update({ ...state, undone: [...new Set([...state.undone, batchId])] })

  async function commit() {
    const chosen = state.files.filter((f) => state.picked.includes(f.name))
    setBusy(true)
    setImporting(true)
    setError(null)
    try {
      const result = await api.uploadMany<InboxResult>('/inbox/commit', chosen, { assignments: JSON.stringify(state.assign), ...formField(state.formats, chosen.map((f) => f.name)) })
      update({ ...state, committed: result, picked: [], undone: [] })
      onImported()
      return result
    } catch (e) {
      setError(errorText(e))
      return null
    } finally {
      setBusy(false)
      setImporting(false)
    }
  }

  const pickedFiles = state.preview?.files.filter((f) => state.picked.includes(f.name)) ?? []
  return { ...state, busy, importing, error, add, remove, assignTo, chooseBank, reread, pick, commit, markUndone, pickedFiles }
}
export type Statements = ReturnType<typeof useStatements>
