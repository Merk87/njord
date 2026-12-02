import { act, render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes, useLocation, useNavigate, type NavigateFunction } from 'react-router-dom'
import { HouseholdProvider } from './lib/household'
import { ThemeProvider } from './theme'

// Renders a page as the app does (theme, household, router) at an address, and reports where the
// router is now, so tests can check what ends up in the URL.
export function renderAt(ui: ReactElement, path = '/', pattern = path.split('?')[0].split('#')[0]) {
  const where: { current: string; navigate: NavigateFunction | null } = { current: path, navigate: null }
  function Spy() {
    const l = useLocation()
    where.navigate = useNavigate()
    where.current = l.pathname + l.search + l.hash
    return null
  }
  const result = render(
    <ThemeProvider>
      <MemoryRouter initialEntries={[path]}>
        <HouseholdProvider>
          <Routes>
            <Route path={pattern} element={ui} />
            <Route path="*" element={<p>Elsewhere</p>} />
          </Routes>
          <Spy />
        </HouseholdProvider>
      </MemoryRouter>
    </ThemeProvider>,
  )
  const back = () => act(() => void where.navigate?.(-1))
  return { ...result, back, location: () => where.current, params: () => new URLSearchParams(where.current.split('?')[1]?.split('#')[0] ?? '') }
}

// A matchMedia that answers for a given window width (the size classes read it).
export function windowWidth(width: number) {
  return (q: string) => {
    const min = Number(/min-width:\s*(\d+)px/.exec(q)?.[1] ?? 0)
    const reduce = q.includes('prefers-reduced-motion')
    return { matches: reduce ? false : width >= min, media: q, addEventListener() {}, removeEventListener() {} } as unknown as MediaQueryList
  }
}
