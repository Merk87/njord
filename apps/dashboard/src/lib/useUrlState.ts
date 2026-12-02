import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { breakpoint } from '../design-tokens'

// Tabs, filters, periods, the person switch and drill-down levels live in the address, so Back,
// refresh and shared links return to the same place. Every page reads and writes them through here.

export type History = 'push' | 'replace'

// Several parameters at once: `set({node: 'grp:saved', payee: null})` changes both in one step
// (null removes a parameter). Push adds a history entry; replace is for typing in a filter.
export function useQueryState() {
  const [params, setParams] = useSearchParams()
  const get = useCallback((key: string) => params.get(key), [params])
  const set = useCallback(
    (patch: Record<string, string | null | undefined>, history: History = 'push') => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          for (const [key, value] of Object.entries(patch)) {
            if (value === null || value === undefined || value === '') next.delete(key)
            else next.set(key, value)
          }
          return next
        },
        { replace: history === 'replace' },
      )
    },
    [setParams],
  )
  return { params, get, set }
}

// One parameter with a default. The default is never written, so plain addresses stay plain.
export function useUrlState<T extends string = string>(
  key: string,
  fallback: NoInfer<T>,
  opts: { values?: readonly T[]; history?: History } = {},
): [T, (value: T) => void] {
  const { get, set } = useQueryState()
  const raw = get(key)
  const allowed = raw !== null && (!opts.values || (opts.values as readonly string[]).includes(raw))
  const value = (allowed ? raw : fallback) as T
  const history = opts.history ?? 'push'
  const update = useCallback((next: T) => set({ [key]: next === fallback ? null : next }, history), [set, key, fallback, history])
  return [value, update]
}

// The person switch: `household` or `member:<id>`. The address wins; a choice is remembered on
// this device as the default for pages opened without one.
export type PersonView = 'household' | `member:${number}`
const VIEW_KEY = 'njord-view'
const isView = (v: string | null): v is PersonView => v === 'household' || (v !== null && /^member:\d{1,9}$/.test(v))

function storedView(): PersonView {
  try {
    const v = localStorage.getItem(VIEW_KEY)
    return isView(v) ? v : 'household'
  } catch {
    return 'household'
  }
}

export function usePersonView(): [PersonView, (view: PersonView) => void] {
  const { get, set } = useQueryState()
  const raw = get('view')
  const view = isView(raw) ? raw : storedView()
  const update = useCallback(
    (next: PersonView) => {
      try {
        localStorage.setItem(VIEW_KEY, next)
      } catch {
        // private mode: the address still carries it
      }
      set({ view: next })
    },
    [set],
  )
  return [view, update]
}

export const memberIdOf = (view: PersonView): number | null => (view === 'household' ? null : Number(view.slice(7)))

// Window size classes (design-tokens.ts). Where the browser cannot tell (tests), assume large.
export type SizeClass = 'compact' | 'medium' | 'expanded' | 'large'
const QUERIES: [SizeClass, number][] = [
  ['large', breakpoint.large],
  ['expanded', breakpoint.expanded],
  ['medium', breakpoint.medium],
]

function currentSize(): SizeClass {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return 'large'
  for (const [name, min] of QUERIES) if (window.matchMedia(`(min-width: ${min}px)`).matches) return name
  return 'compact'
}

export function useSizeClass(): SizeClass {
  const [size, setSize] = useState<SizeClass>(currentSize)
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const lists = QUERIES.map(([, min]) => window.matchMedia(`(min-width: ${min}px)`))
    const update = () => setSize(currentSize())
    lists.forEach((l) => l.addEventListener?.('change', update))
    return () => lists.forEach((l) => l.removeEventListener?.('change', update))
  }, [])
  return size
}

export const isWide = (size: SizeClass) => size === 'expanded' || size === 'large'
