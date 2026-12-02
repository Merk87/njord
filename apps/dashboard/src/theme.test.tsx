import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { members, palette } from './lib/palette'
import { ThemeProvider, useTheme } from './theme'

function Probe() {
  const { mode, toggle } = useTheme()
  return <button onClick={toggle}>mode:{mode}</button>
}

function stubPrefersDark(dark: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('dark') ? dark : !dark,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.className = ''
  document.documentElement.removeAttribute('style')
})

describe('ThemeProvider', () => {
  it('starts from the system preference and applies the class and CSS variables', () => {
    stubPrefersDark(true)
    render(<ThemeProvider><Probe /></ThemeProvider>)
    expect(screen.getByRole('button')).toHaveTextContent('mode:dark')
    expect(document.documentElement).toHaveClass('dark')
    expect(document.documentElement.style.getPropertyValue('--color-page')).not.toBe('')
  })

  it('writes the Corriente tokens with kebab-case names, including flow and member colours', () => {
    stubPrefersDark(false)
    render(<ThemeProvider><Probe /></ThemeProvider>)
    const style = document.documentElement.style
    expect(style.getPropertyValue('--color-surface-2')).toBe(palette.light.surface2)
    expect(style.getPropertyValue('--color-flow-saved')).toBe(palette.light.flowSaved)
    expect(style.getPropertyValue('--color-member-1')).toBe(members.light[0])
    expect(style.getPropertyValue('--color-member-8')).toBe(members.light[7])
  })

  it('toggles, persists the choice, and prefers a stored choice on the next load', async () => {
    stubPrefersDark(true)
    const { unmount } = render(<ThemeProvider><Probe /></ThemeProvider>)
    await act(async () => userEvent.click(screen.getByRole('button')))
    expect(screen.getByRole('button')).toHaveTextContent('mode:light')
    expect(document.documentElement).not.toHaveClass('dark')
    expect(localStorage.getItem('njord-theme')).toBe('light')
    unmount()
    render(<ThemeProvider><Probe /></ThemeProvider>)
    expect(screen.getByRole('button')).toHaveTextContent('mode:light')
  })
})

describe('Theme preference', () => {
  function Choice() {
    const { mode, preference, setPreference } = useTheme()
    return (
      <>
        <p>
          mode:{mode} preference:{preference}
        </p>
        <button onClick={() => setPreference('light')}>light</button>
        <button onClick={() => setPreference('system')}>system</button>
      </>
    )
  }

  it('can match the device, or be fixed to light or dark, and remembers the choice', async () => {
    stubPrefersDark(true)
    render(<ThemeProvider><Choice /></ThemeProvider>)
    expect(screen.getByText('mode:dark preference:system')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'light' }))
    expect(screen.getByText('mode:light preference:light')).toBeInTheDocument()
    expect(localStorage.getItem('njord-theme')).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'system' }))
    expect(screen.getByText('mode:dark preference:system')).toBeInTheDocument()
    expect(localStorage.getItem('njord-theme')).toBeNull()
  })
})
