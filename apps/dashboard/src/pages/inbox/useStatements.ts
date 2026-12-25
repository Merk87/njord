import { api, errorText } from '../../api/client'
import { asksWhose } from '../../components/imports/fileCards'
import type { InboxFile, InboxResult, InboxTarget } from '../../types'
import { loadActivity, loadStatements, saveActivity, saveStatements, useActivity, useStored, type Read, type StatementsState } from './store'

// A file is ticked for import when at least one of its accounts is ready (recognised, clean, new,
// not suspicious) and none needs an answer. Accounts with nothing new, or that cannot be read, are
// left out and do not hold the file back: the server imports each account on its own. This is the
// same reading the file cards give (components/imports/fileCards.ts).
export function readyByDefault(file: InboxFile): boolean {
  if (file.error || file.format_needed || file.targets.length === 0) return false
  const leftOut = (t: InboxTarget) => !!t.result || !!t.error || (t.account_id !== null && (!t.summary.can_commit || (t.summary.new ?? 0) === 0))
  const ready = (t: InboxTarget) => !leftOut(t) && t.account_id !== null && (t.summary.warnings ?? []).length === 0
  return file.targets.some(ready) && file.targets.every((t) => ready(t) || leftOut(t))
}

const isBalanceKind = (t: InboxTarget) => /mortgage/i.test(t.kind)
// What a target adds: transactions, and balance records (a mortgage statement adds balances).
export function adds(t: InboxTarget): { transactions: number; balances: number } {
  if (isBalanceKind(t)) return { transactions: 0, balances: t.summary.balances_new ?? t.summary.new ?? 0 }
  return { transactions: t.summary.new ?? 0, balances: t.summary.balances_new ?? 0 }
}
// What is still to import: a part that already has its outcome adds nothing more.
export function totals(files: InboxFile[]) {
  let transactions = 0
  let balances = 0
  for (const f of files) for (const t of f.targets) {
    if (t.result) continue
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

// An imported part is settled: it keeps its result, so no other account can be chosen for it. Undo
// is the way to correct it. The other parts of its file can still be answered and imported.
export const wasImported = (file: InboxFile) => file.targets.some((t) => t.result?.status === 'imported')
const isStanding = (t: InboxTarget, undone: number[]) => t.result?.status === 'imported' && !(typeof t.result.batch_id === 'number' && undone.includes(t.result.batch_id))
const reopened = (t: InboxTarget): InboxTarget => ({ ...t, result: undefined })
// "Needs account" is a question still to answer, not an outcome.
const stillAsking = (file: InboxFile): InboxFile => ({ ...file, targets: file.targets.map((t) => (t.result?.status === 'needs account' ? reopened(t) : t)) })
// A file read or sent again: its parts that had an outcome keep it, whatever the server says now.
const keepOutcomes = (held: InboxFile | undefined, now: InboxFile): InboxFile => {
  const settled = new Map((held?.targets ?? []).filter((t) => t.result).map((t) => [t.key, t]))
  if (!held || settled.size === 0) return now
  if (now.error || now.format_needed) return held
  const news = new Map(now.targets.map((t) => [t.key, t]))
  return { ...now, targets: held.targets.map((t) => settled.get(t.key) ?? news.get(t.key) ?? t) }
}
const sameBytes = async (a: File, b: File) => {
  if (a.size !== b.size) return false
  const [x, y] = (await Promise.all([a.arrayBuffer(), b.arrayBuffer()])).map((buffer) => new Uint8Array(buffer))
  return x.every((byte, i) => byte === y[i])
}
// A file with an answer that no read has succeeded with waits: what is on screen is not what was asked.
export const isUnread = (file: InboxFile, unread: Record<string, number>) => file.targets.some((t) => unread[t.key] !== undefined)
// A tick approves what was on screen: these accounts and these warnings, no others.
const approved = (file: InboxFile) => JSON.stringify(file.targets.map((t) => [t.key, t.account_id, t.summary.warnings ?? []]))
const without = <T,>(record: Record<string, T>, drop: (key: string) => boolean): Record<string, T> => Object.fromEntries(Object.entries(record).filter(([key]) => !drop(key)))
const ofFiles = (names: string[]) => (key: string) => names.some((n) => key.startsWith(`${n}::`))

// The bank chosen for a file is sent only for files that have one (and only when there is one).
const formField = (formats: Record<string, number>, names: string[]): Record<string, string> => {
  const own = Object.fromEntries(Object.entries(formats).filter(([name]) => names.includes(name)))
  return Object.keys(own).length > 0 ? { formats: JSON.stringify(own) } : {}
}

// Steps 1 and 2 share one set of files: what was added, which account each is, what would be
// imported, and the result. Kept for the session per month, with whatever is still under way.
// While an import runs nothing else is taken, so its result cannot be overwritten.
export function useStatements(month: string, onImported: () => void) {
  const state = useStored(month)
  const under = useActivity(month)
  const busy = under.reading !== null || under.importing !== null
  const importing = under.importing !== null
  const update = (next: Partial<StatementsState>) => saveStatements(month, { ...loadStatements(month), ...next })
  const locked = () => loadActivity(month).importing !== null

  // From the store, not this render: an answer can come from a sheet opened before the last read.
  // It builds on the read still out, or else on the answers that could not be read yet.
  const latest = (): Read => {
    const held = loadStatements(month)
    return loadActivity(month).reading ?? { ...held, assign: { ...held.assign, ...held.unread } }
  }
  // An answer is for the file its card was read from, not for one that replaced it since.
  const superseded = (name: string) => latest().files.find((f) => f.name === name) !== state.files.find((f) => f.name === name)

  async function preview({ files, assign, formats, picked, unticked }: Read) {
    const mine = { files, assign, formats, picked, unticked }
    saveActivity(month, { reading: mine, error: null })
    // A newer read, or signing out, makes this one's answer worth nothing.
    const replaced = () => loadActivity(month).reading !== mine
    const names = files.map((f) => f.name)
    // A file with an imported part keeps it; it is read again only while another part is open.
    const imported = (loadStatements(month).committed?.files ?? []).filter((f) => wasImported(f) && names.includes(f.name))
    const settled = imported.filter((f) => f.targets.every((t) => t.result))
    const toRead = files.filter((f) => !settled.some((s) => s.name === f.name))
    // What was imported stays beside what is read now.
    const accept = (out: InboxResult) => {
      const held = loadStatements(month)
      const before = new Map((held.preview?.files ?? []).map((f) => [f.name, f]))
      const read = out.files.map((f) => keepOutcomes(imported.find((i) => i.name === f.name), f))
      const shown = [...settled, ...read.filter((f) => !settled.some((s) => s.name === f.name))].sort((a, b) => names.indexOf(a.name) - names.indexOf(b.name))
      const ticked = read.filter((f) => {
        // A file with a part that asks whose it is is never ticked, not even if it was before.
        if (f.targets.some(asksWhose)) return false
        const old = before.get(f.name)
        const kept = mine.picked.includes(f.name) && (!old || approved(old) === approved(f))
        return kept || (!mine.unticked.includes(f.name) && readyByDefault(f))
      })
      saveStatements(month, {
        files,
        assign,
        formats,
        preview: { ...out, files: shown },
        picked: ticked.map((f) => f.name),
        unticked: mine.unticked,
        unread: {},
        committed: imported.length > 0 ? { ...out, files: imported } : null,
        undone: imported.length > 0 ? held.undone : [],
      })
    }
    if (toRead.length === 0) {
      accept({ files: [] })
      saveActivity(month, { reading: null })
      return
    }
    try {
      const out = await api.uploadMany<InboxResult>('/inbox/preview', toRead, { assignments: JSON.stringify(assign), ...formField(formats, toRead.map((f) => f.name)) })
      if (replaced()) return
      accept(out)
      saveActivity(month, { reading: null })
    } catch (e) {
      if (replaced()) return
      // The answers this read was for are kept aside: their files wait until one is read with them.
      const held = loadStatements(month)
      const shown = new Set((held.preview?.files ?? []).flatMap((f) => f.targets.map((t) => t.key)))
      update({ unread: { ...held.unread, ...Object.fromEntries(Object.entries(mine.assign).filter(([key, id]) => shown.has(key) && held.assign[key] !== id)) } })
      saveActivity(month, { reading: null, error: errorText(e) })
    }
  }

  // Takes files off the screen at once, with their questions, ticks and results, whether or not the
  // next read succeeds.
  const drop = (names: string[]) => {
    const stored = loadStatements(month)
    const gone = ofFiles(names)
    const kept = <T extends { name: string }>(list: T[]) => list.filter((f) => !names.includes(f.name))
    const results = kept(stored.committed?.files ?? [])
    update({
      files: kept(stored.files),
      formats: without(stored.formats, (n) => names.includes(n)),
      picked: stored.picked.filter((n) => !names.includes(n)),
      unticked: stored.unticked.filter((n) => !names.includes(n)),
      assign: without(stored.assign, gone),
      unread: without(stored.unread, gone),
      preview: stored.preview && { ...stored.preview, files: kept(stored.preview.files) },
      committed: stored.committed && results.length > 0 ? { ...stored.committed, files: results } : null,
    })
  }

  // New files join the ones already added (a file with the same name replaces the old one).
  // Imported files stay, with their results and Undo; preview() does not upload them again. A file
  // is known by its name, so none may take the name of an import that has not been undone. The same
  // file may come back for the parts of it that are not in: undone, never answered or held back.
  const add = (incoming: File[]) => {
    if (locked()) return
    const { committed, undone, files } = loadStatements(month)
    const unfinished = (committed?.files ?? []).filter(
      (f) => f.targets.some((t) => isStanding(t, undone)) && f.targets.some((t) => !isStanding(t, undone) && t.result?.status !== 'nothing new'),
    )
    const back = incoming.flatMap((f) => {
      const held = unfinished.some((u) => u.name === f.name) && files.find((h) => h.name === f.name)
      return held ? [{ f, held }] : []
    })
    if (back.length === 0) return take(incoming, [])
    void Promise.all(back.map(({ f, held }) => sameBytes(f, held).catch(() => false))).then((same) => {
      const now = loadStatements(month).files
      // Signed out, or the file was taken off meanwhile: what was added belongs to neither.
      if (back.every(({ held }) => now.includes(held))) take(incoming, back.filter((_, i) => same[i]).map(({ f }) => f.name))
    })
  }
  const take = (incoming: File[], again: string[]) => {
    if (locked()) return
    if (again.length > 0) {
      const { committed, undone } = loadStatements(month)
      const reopen = (f: InboxFile) => ({ ...f, targets: f.targets.map((t) => (isStanding(t, undone) || t.result?.status === 'nothing new' ? t : reopened(t))) })
      update({ committed: committed && { ...committed, files: committed.files.map((f) => (again.includes(f.name) ? reopen(f) : f)) } })
    }
    const { committed, undone } = loadStatements(month)
    const standing = (committed?.files ?? []).filter((f) => f.targets.some((t) => isStanding(t, undone))).map((f) => f.name)
    const list = incoming.filter((f) => !standing.includes(f.name))
    const refused = incoming.filter((f) => standing.includes(f.name) && !again.includes(f.name)).map((f) => `${f.name} is already imported. If this is a different file, rename it and add it again.`)
    const say = () => {
      if (refused.length > 0) saveActivity(month, { error: refused.join(' ') })
    }
    if (list.length === 0 && again.length === 0) return say()
    const names = list.map((f) => f.name)
    const asked = [...names, ...again]
    const base = latest()
    const held = base.files.filter((f) => !names.includes(f.name))
    // A file that replaces another of the same name is a different file: what was answered for the
    // old one (ticked or not, which bank, which account) is asked again. One that came back is
    // the same file, so its bank stands.
    const next = {
      files: [...held, ...list],
      assign: without(base.assign, ofFiles(asked)),
      formats: without(base.formats, (n) => names.includes(n)),
      picked: base.picked.filter((n) => !asked.includes(n)),
      unticked: base.unticked.filter((n) => !asked.includes(n)),
    }
    // What was read from a replaced file leaves the screen now.
    const replaced = loadStatements(month).preview?.files.some((f) => names.includes(f.name))
    if (replaced) {
      drop(names)
      // The new file is held from now, so that its card says it is being read.
      update({ files: next.files })
    }
    void preview(next)
    say() // after preview() has cleared the last error
  }
  const remove = (name: string) => {
    if (locked()) return
    const base = latest()
    const files = base.files.filter((f) => f.name !== name)
    drop([name])
    if (files.length > 0) {
      return void preview({ ...base, files, assign: without(base.assign, ofFiles([name])), formats: without(base.formats, (n) => n === name), picked: base.picked.filter((n) => n !== name) })
    }
    // Nothing left to read: a preview still out must not bring the file back.
    saveActivity(month, { reading: null })
    update({ files, formats: {}, preview: null, picked: [], unticked: [], unread: {}, committed: null, undone: [] })
  }
  const assignTo = (target: InboxTarget, accountId: number) => {
    const shown = state.preview?.files.find((f) => f.targets.some((t) => t.key === target.key))
    if (locked() || !shown || superseded(shown.name)) return
    const base = latest()
    void preview({ ...base, assign: { ...base.assign, [target.key]: accountId } })
  }
  // "Which bank is this?": the file is read again as that bank's CSV.
  const chooseBank = (name: string, formatId: number) => {
    if (locked() || superseded(name)) return
    const base = latest()
    void preview({ ...base, formats: { ...base.formats, [name]: formatId } })
  }
  // Read everything again: a bank's columns were just saved, or an answer could not be read.
  const reread = () => {
    if (!locked()) void preview(latest())
  }
  // Give up one answer that could not be read: that part is again as it is on screen. The file
  // still waits for any other answer of its own.
  const keepShown = (key: string) => {
    if (busy) return
    update({ unread: without(loadStatements(month).unread, (k) => k === key) })
    saveActivity(month, { error: null })
  }
  const pick = (name: string, on: boolean) => {
    if (locked()) return
    const set = (names: string[], add: boolean) => (add ? [...new Set([...names, name])] : names.filter((n) => n !== name))
    const out = loadActivity(month).reading
    if (out) {
      out.picked = set(out.picked, on)
      out.unticked = set(out.unticked, !on)
    }
    const held = loadStatements(month)
    update({ picked: set(held.picked, on), unticked: set(held.unticked, !on) })
  }

  // Kept with the result, so coming back to the month does not offer Undo again.
  const markUndone = (batchId: number) => update({ undone: [...new Set([...loadStatements(month).undone, batchId])] })

  const unreadFiles = (state.preview?.files ?? []).filter((f) => isUnread(f, state.unread)).map((f) => f.name)
  const picked = state.picked.filter((n) => !unreadFiles.includes(n))

  // What commit says about accounts, for the files it sends and no others: the answers given for
  // their targets and, as the server does not work a balance match out again, the account that was
  // on screen for each target matched that way.
  const commitAssignments = (names: string[]): Record<string, number> =>
    Object.fromEntries(
      (state.preview?.files ?? [])
        .filter((f) => names.includes(f.name))
        .flatMap((f) => f.targets)
        .filter((t) => !t.result)
        .flatMap((t) => {
          const account = t.matched_by === 'balance' && t.account_id !== null ? t.account_id : state.assign[t.key]
          return account === undefined ? [] : [[t.key, account]]
        }),
    )

  async function commit() {
    const under = loadActivity(month)
    if (under.reading || under.importing) return null
    const chosen = state.files.filter((f) => picked.includes(f.name))
    const names = chosen.map((f) => f.name)
    // Parts that already have their outcome: the server leaves them alone, undone ones included.
    const skip = (state.preview?.files ?? []).filter((f) => names.includes(f.name)).flatMap((f) => f.targets.filter((t) => t.result).map((t) => t.key))
    const run = {}
    saveActivity(month, { importing: run, error: null })
    const signedOut = () => loadActivity(month).importing !== run
    try {
      const result = await api.uploadMany<InboxResult>('/inbox/commit', chosen, {
        assignments: JSON.stringify(commitAssignments(names)),
        ...formField(state.formats, names),
        ...(skip.length > 0 ? { skip: JSON.stringify(skip) } : {}),
      })
      if (signedOut()) return null
      const held = loadStatements(month)
      const before = new Map((held.preview?.files ?? []).map((f) => [f.name, f]))
      const sent = new Map(result.files.map((f) => [f.name, stillAsking(keepOutcomes(before.get(f.name), f))]))
      update({
        preview: held.preview && { ...held.preview, files: held.preview.files.map((f) => sent.get(f.name) ?? f) },
        committed: { ...result, files: [...(held.committed?.files ?? []).filter((f) => !sent.has(f.name)), ...sent.values()] },
        picked: held.picked.filter((n) => !names.includes(n)),
      })
      saveActivity(month, { importing: null })
      onImported()
      return result
    } catch (e) {
      if (!signedOut()) saveActivity(month, { importing: null, error: errorText(e) })
      return null
    }
  }

  const pickedFiles = state.preview?.files.filter((f) => picked.includes(f.name)) ?? []
  return { ...state, picked, busy, importing, error: under.error, add, remove, assignTo, chooseBank, reread, keepShown, pick, commit, markUndone, pickedFiles }
}
export type Statements = ReturnType<typeof useStatements>
