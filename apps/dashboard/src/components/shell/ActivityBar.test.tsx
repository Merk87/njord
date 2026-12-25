import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import { ActivityBar } from './ActivityBar'

let answer: (r: Response) => void
beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => (answer = r))))
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('ActivityBar', () => {
  it('shows a working bar once a request has been out for a moment, and hides it when it answers', async () => {
    render(<ActivityBar />)
    const call = api.post('/inbox/commit', {})
    await act(() => vi.advanceTimersByTimeAsync(200))
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(100))
    expect(screen.getByRole('progressbar', { name: 'Working…' })).toBeInTheDocument()
    await act(async () => {
      answer(new Response('{}', { status: 200 }))
      await call
    })
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
  })
})
