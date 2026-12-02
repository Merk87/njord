import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { members, palette } from './lib/palette'

type Mode = 'light' | 'dark'
export type ThemePreference = 'system' | Mode
const KEY = 'njord-theme'
const QUERY = '(prefers-color-scheme: dark)'

interface ThemeValue {
  mode: Mode
  preference: ThemePreference
  setPreference: (p: ThemePreference) => void
  toggle: () => void
}
const ThemeContext = createContext<ThemeValue | null>(null)

function storedPreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(KEY)
    return stored === 'light' || stored === 'dark' ? stored : 'system'
  } catch {
    return 'system'
  }
}
const deviceMode = (): Mode => (window.matchMedia?.(QUERY).matches ? 'dark' : 'light')

// surface2 → surface-2, flowSaved → flow-saved
export const cssName = (key: string) => key.replace(/([a-z])([A-Z0-9])/g, '$1-$2').toLowerCase()

export function applyTheme(mode: Mode) {
  const root = document.documentElement
  root.classList.toggle('dark', mode === 'dark')
  root.style.colorScheme = mode
  for (const [name, value] of Object.entries(palette[mode])) {
    root.style.setProperty(`--color-${cssName(name)}`, value)
  }
  members[mode].forEach((value, i) => root.style.setProperty(`--color-member-${i + 1}`, value))
}

// Light, dark, or whatever the device uses (the default). A fixed choice is kept on this device.
export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPref] = useState<ThemePreference>(storedPreference)
  const [device, setDevice] = useState<Mode>(deviceMode)
  const mode: Mode = preference === 'system' ? device : preference
  useEffect(() => applyTheme(mode), [mode])
  useEffect(() => {
    const list = window.matchMedia?.(QUERY)
    if (!list?.addEventListener) return
    const update = () => setDevice(list.matches ? 'dark' : 'light')
    list.addEventListener('change', update)
    return () => list.removeEventListener('change', update)
  }, [])
  const setPreference = useCallback((p: ThemePreference) => {
    try {
      if (p === 'system') localStorage.removeItem(KEY)
      else localStorage.setItem(KEY, p)
    } catch {
      // not remembered on this device
    }
    setPref(p)
  }, [])
  const toggle = useCallback(() => setPreference(mode === 'dark' ? 'light' : 'dark'), [mode, setPreference])
  const value = useMemo(() => ({ mode, preference, setPreference, toggle }), [mode, preference, setPreference, toggle])
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme(): ThemeValue {
  const value = useContext(ThemeContext)
  if (!value) throw new Error('useTheme must be used inside ThemeProvider')
  return value
}

export function usePalette() {
  return palette[useTheme().mode]
}
