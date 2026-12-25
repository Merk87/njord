import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from './api/client'
import { AuthProvider, useAuth } from './auth'
import { loadStatements, loadTyped, saveStatements, saveTyped } from './pages/inbox/store'

const wrapper = ({ children }: { children: ReactNode }) => <AuthProvider>{children}</AuthProvider>

describe('signing out', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.mocked(api.get).mockResolvedValue({ csrf_token: 't', user: { id: 1, username: 'alex', member_id: 1, member_name: 'Alex' } })
    vi.mocked(api.post).mockResolvedValue(undefined)
  })

  it('forgets the balances and files of an unfinished month close, and keeps the theme', async () => {
    localStorage.setItem('njord-theme', 'dark')
    saveTyped('2026-11', { 1: '1234.56' })
    saveStatements('2026-11', { files: [new File(['a'], 'a.csv')], assign: {}, formats: {}, preview: null, picked: [], unticked: [], unread: {}, committed: null, undone: [] })
    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.state.status).toBe('authed'))
    await act(() => result.current.signOut())
    expect(loadTyped('2026-11')).toEqual({})
    expect(loadStatements('2026-11').files).toEqual([])
    expect(localStorage.getItem('njord-theme')).toBe('dark')
  })
})
