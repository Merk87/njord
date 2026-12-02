import { afterEach, describe, expect, it, vi } from 'vitest'
import { now } from './clock'
import { isoDate } from './dates'

describe('now', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.useRealTimers()
  })

  it('is the real date when no demo date is set', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 2, 4, 9, 30))
    expect(isoDate(now())).toBe('2026-03-04')
  })

  it('is the demo date when one is set, whatever the real date', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 2, 4, 23, 59))
    vi.stubEnv('VITE_DEMO_TODAY', '2026-12-02')
    expect(isoDate(now())).toBe('2026-12-02')
  })
})
