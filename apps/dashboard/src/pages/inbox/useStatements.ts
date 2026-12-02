import { useEffect, useState } from 'react'
import { api, ApiError } from '../../api/client'
import type { InboxFile, InboxResult, InboxTarget } from '../../types'
import { loadStatements, saveStatements, type StatementsState } from './store'

const fail = (e: unknown) => (e instanceof ApiError ? e.message : 'Could not reach the server')

// A file is ticked for import when everything in it is recognised, clean, new and not suspicious.
export function readyByDefault(file: InboxFile): boolean {
  return (
    !file.error &&
    file.targets.length > 0 &&
    file.targets.every((t) => t.account_id !== null && !t.error && t.summary.can_commit && (t.summary.new ?? 0) > 0 && (t.summary.warnings ?? []).length === 0)
  )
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
export function addedBy(result: InboxResult) {
  let transactions = 0
  let balances = 0
  for (const f of result.files) for (const t of f.targets) {
    const added = t.result?.status === 'imported' ? t.result.added : 0
    if (isBalanceKind(t)) balances += added
    else {
      transactions += added
      if (t.result?.status === 'imported') balances += t.summary.balances_new ?? 0
    }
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
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setState(loadStatements(month)), [month])
  const update = (next: StatementsState) => {
    saveStatements(month, next)
    setState(next)
  }

  async function preview(files: File[], assign: Record<string, number>, keepPicks: string[] | null) {
    setBusy(true)
    setError(null)
    try {
      const out = await api.uploadMany<InboxResult>('/inbox/preview', files, { assignments: JSON.stringify(assign) })
      const picked = out.files.filter((f) => (keepPicks?.includes(f.name) ?? false) || readyByDefault(f)).map((f) => f.name)
      update({ files, assign, preview: out, picked, committed: null })
    } catch (e) {
      setError(fail(e))
    } finally {
      setBusy(false)
    }
  }

  // New files join the ones already added (a file with the same name replaces the old one).
  const add = (list: File[]) => {
    const names = new Set(list.map((f) => f.name))
    void preview([...state.files.filter((f) => !names.has(f.name)), ...list], state.assign, state.picked)
  }
  const remove = (name: string) => {
    const files = state.files.filter((f) => f.name !== name)
    if (files.length === 0) update({ ...state, files, preview: null, picked: [], committed: null })
    else void preview(files, state.assign, state.picked)
  }
  const assignTo = (target: InboxTarget, accountId: number) => void preview(state.files, { ...state.assign, [target.key]: accountId }, state.picked)
  const pick = (name: string, on: boolean) => update({ ...state, picked: on ? [...new Set([...state.picked, name])] : state.picked.filter((n) => n !== name) })

  async function commit() {
    const chosen = state.files.filter((f) => state.picked.includes(f.name))
    setBusy(true)
    setError(null)
    try {
      const result = await api.uploadMany<InboxResult>('/inbox/commit', chosen, { assignments: JSON.stringify(state.assign) })
      update({ ...state, committed: result, picked: [] })
      onImported()
      return result
    } catch (e) {
      setError(fail(e))
      return null
    } finally {
      setBusy(false)
    }
  }

  const pickedFiles = state.preview?.files.filter((f) => state.picked.includes(f.name)) ?? []
  return { ...state, busy, error, add, remove, assignTo, pick, commit, pickedFiles }
}
export type Statements = ReturnType<typeof useStatements>
