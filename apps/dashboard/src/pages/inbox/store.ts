import { useSyncExternalStore } from 'react'
import type { InboxResult } from '../../types'

// What a month close keeps while you leave it and come back ("Save and finish later").
// Files cannot be stored by the browser, so they stay in memory for this session; typed balances
// and the last step are kept on this device, per month. Nothing is sent before Import or Save.

export interface StatementsState {
  files: File[]
  assign: Record<string, number>
  formats: Record<string, number> // the bank chosen for a file whose header several formats share
  preview: InboxResult | null
  picked: string[]
  unticked: string[] // files the person unticked: the default never ticks them again
  unread: Record<string, number> // answers, by target, that no read has succeeded with yet
  committed: InboxResult | null // what has been imported, kept while its files are held
  undone: number[] // batch ids undone from the Inbox since the commit
}

// What a read was asked to use.
export type Read = Pick<StatementsState, 'files' | 'assign' | 'formats' | 'picked' | 'unticked'>
// What is under way for a month. It outlives the screen that started it, so a screen that comes
// back sees it, and signing out drops it, so that what answers afterwards is ignored.
export interface Activity {
  reading: Read | null // the newest read still out
  importing: object | null // the import still out
  error: string | null
}

const memory = new Map<string, StatementsState>()
const activity = new Map<string, Activity>()
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((l) => l())
const NOTHING: StatementsState = { files: [], assign: {}, formats: {}, preview: null, picked: [], unticked: [], unread: {}, committed: null, undone: [] }
const IDLE: Activity = { reading: null, importing: null, error: null }

export const loadStatements = (month: string) => memory.get(month) ?? NOTHING
export const saveStatements = (month: string, state: StatementsState) => {
  memory.set(month, state)
  changed()
}
export const loadActivity = (month: string) => activity.get(month) ?? IDLE
export const saveActivity = (month: string, next: Partial<Activity>) => {
  activity.set(month, { ...loadActivity(month), ...next })
  changed()
}
export const forgetStatements = () => {
  memory.clear()
  activity.clear()
  changed()
}

const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
export const useStored = (month: string) => useSyncExternalStore(subscribe, () => loadStatements(month))
export const useActivity = (month: string) => useSyncExternalStore(subscribe, () => loadActivity(month))

const PREFIX = 'njord-close-'
const key = (month: string, what: string) => `${PREFIX}${month}-${what}`

// Signing out forgets every unfinished month close: typed balances, steps and held files.
export function forgetCloseDrafts() {
  forgetStatements()
  try {
    for (const k of Object.keys(localStorage)) if (k.startsWith(PREFIX)) localStorage.removeItem(k)
  } catch {
    // nothing was kept
  }
}

export function loadTyped(month: string): Record<number, string> {
  try {
    const raw = localStorage.getItem(key(month, 'balances'))
    const parsed: unknown = raw ? JSON.parse(raw) : {}
    if (!parsed || typeof parsed !== 'object') return {}
    const out: Record<number, string> = {}
    for (const [k, v] of Object.entries(parsed)) if (/^\d+$/.test(k) && typeof v === 'string' && v.length <= 30) out[Number(k)] = v
    return out
  } catch {
    return {}
  }
}
export function saveTyped(month: string, values: Record<number, string>) {
  try {
    const kept = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim() !== ''))
    if (Object.keys(kept).length === 0) localStorage.removeItem(key(month, 'balances'))
    else localStorage.setItem(key(month, 'balances'), JSON.stringify(kept))
  } catch {
    // nothing to keep it in; the values stay on screen
  }
}

export function loadStep(month: string): string | null {
  try {
    const v = localStorage.getItem(key(month, 'step'))
    return v && /^[1-4]$/.test(v) ? v : null
  } catch {
    return null
  }
}
export function saveStep(month: string, step: string) {
  try {
    localStorage.setItem(key(month, 'step'), step)
  } catch {
    // not remembered; the address still has it
  }
}
