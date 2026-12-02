import { act, render, renderHook, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { usePersonView, useQueryState, useSizeClass, useUrlState } from './useUrlState'

let location = ''
function Spy() {
  const l = useLocation()
  location = l.pathname + l.search
  return null
}
const wrap = (path: string) =>
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="*" element={<>{children}<Spy /></>} />
        </Routes>
      </MemoryRouter>
    )
  }

describe('useUrlState', () => {
  it('reads a query parameter and falls back when it is missing', () => {
    const { result } = renderHook(() => useUrlState('tab', 'activity'), { wrapper: wrap('/accounts/3?tab=balances') })
    expect(result.current[0]).toBe('balances')
    const other = renderHook(() => useUrlState('tab', 'activity'), { wrapper: wrap('/accounts/3') })
    expect(other.result.current[0]).toBe('activity')
  })

  it('ignores a value that is not allowed', () => {
    const { result } = renderHook(() => useUrlState('days', '30', { values: ['30', '60', '90'] }), { wrapper: wrap('/cash-plan?days=7') })
    expect(result.current[0]).toBe('30')
  })

  it('writes the parameter, keeps the others and drops it again at the default', () => {
    const { result } = renderHook(() => useUrlState('tab', 'activity'), { wrapper: wrap('/accounts/3?view=member:2') })
    act(() => result.current[1]('details'))
    expect(location).toBe('/accounts/3?view=member%3A2&tab=details')
    expect(result.current[0]).toBe('details')
    act(() => result.current[1]('activity'))
    expect(location).toBe('/accounts/3?view=member%3A2')
  })

  it('adds a history entry by default so Back undoes the change', async () => {
    function Probe() {
      const [tab, setTab] = useUrlState('tab', 'a')
      const navigate = useNavigate()
      return (
        <>
          <p>tab {tab}</p>
          <button onClick={() => setTab('b')}>B</button>
          <button onClick={() => navigate(-1)}>Back</button>
        </>
      )
    }
    render(<Probe />, { wrapper: wrap('/x') })
    await userEvent.click(screen.getByRole('button', { name: 'B' }))
    expect(screen.getByText('tab b')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    expect(screen.getByText('tab a')).toBeInTheDocument()
  })
})

describe('useQueryState', () => {
  it('sets and clears several parameters in one navigation', () => {
    const { result } = renderHook(() => useQueryState(), { wrapper: wrap('/flow?period=month&node=grp%3Aeveryday&payee=Fresco') })
    expect(result.current.get('node')).toBe('grp:everyday')
    act(() => result.current.set({ node: 'dst:everyday:Food', payee: null }))
    expect(location).toBe('/flow?period=month&node=dst%3Aeveryday%3AFood')
  })
})

describe('usePersonView', () => {
  beforeEach(() => localStorage.clear())

  it('defaults to the household', () => {
    const { result } = renderHook(() => usePersonView(), { wrapper: wrap('/') })
    expect(result.current[0]).toBe('household')
  })

  it('takes the view from the address and remembers a choice as the default', () => {
    const { result } = renderHook(() => usePersonView(), { wrapper: wrap('/?view=member:2') })
    expect(result.current[0]).toBe('member:2')
    act(() => result.current[1]('member:1'))
    expect(location).toBe('/?view=member%3A1')
    expect(localStorage.getItem('njord-view')).toBe('member:1')
    const later = renderHook(() => usePersonView(), { wrapper: wrap('/accounts') })
    expect(later.result.current[0]).toBe('member:1')
  })

  it('rejects anything that is not a household or member view', () => {
    const { result } = renderHook(() => usePersonView(), { wrapper: wrap('/?view=<script>') })
    expect(result.current[0]).toBe('household')
  })
})

describe('useSizeClass', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('is large when the browser cannot tell', () => {
    vi.stubGlobal('matchMedia', undefined)
    const { result } = renderHook(() => useSizeClass())
    expect(result.current).toBe('large')
  })

  it('follows the Corriente breakpoints', () => {
    const width = 390
    vi.stubGlobal('matchMedia', (q: string) => {
      const min = Number(/min-width:\s*(\d+)px/.exec(q)?.[1] ?? 0)
      return { matches: width >= min, media: q, addEventListener() {}, removeEventListener() {} }
    })
    const { result } = renderHook(() => useSizeClass())
    expect(result.current).toBe('compact')
  })
})
