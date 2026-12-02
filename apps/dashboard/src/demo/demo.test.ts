import { renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../api/client'
import { useApi } from '../lib/useApi'
import { demoFileName, demoKey } from './key'
import { NOT_IN_DEMO, NOTHING_SAVED } from './mode'

describe('the request key', () => {
  it('ignores the order and the encoding of the query', () => {
    expect(demoKey('GET', '/reports/flow?period=month&end=2026-11-30')).toBe(demoKey('GET', '/reports/flow?end=2026-11-30&period=month'))
    expect(demoKey('GET', '/reports/flow?payee=Corner%20Grocer%20%26%20Co')).toBe(demoKey('GET', '/reports/flow?payee=Corner+Grocer+%26+Co'))
    expect(demoKey('get', '/members')).toBe('["GET","/members",[]]')
    expect(demoKey('GET', '/reports/flow?payee=Corner%20Grocer%20%26%20Co&period=month')).toBe('["GET","/reports/flow",[["payee","Corner Grocer & Co"],["period","month"]]]')
  })

  it('tells different requests apart', () => {
    expect(demoKey('GET', '/transactions?category=Food')).not.toBe(demoKey('GET', '/transactions?category=Fuel'))
    expect(demoKey('GET', '/reports/flow?view=member%3A1')).not.toBe(demoKey('GET', '/reports/flow'))
  })

  it('names the file by a hash of the key', async () => {
    const name = await demoFileName('["GET","/members",[]]')
    expect(name).toMatch(/^[0-9a-f]{32}\.json$/)
    expect(await demoFileName('["GET","/members",[]]')).toBe(name)
    expect(await demoFileName('["GET","/meta",[]]')).not.toBe(name)
  })
})

describe('the API client in a demo build', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    vi.stubEnv('VITE_DEMO', '1')
    vi.stubGlobal('fetch', fetchMock)
    fetchMock.mockReset()
  })
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  const answer = (status: number, body: unknown) => new Response(JSON.stringify({ status, body }), { status: 200 })

  it('reads a GET from the recorded file for that request', async () => {
    fetchMock.mockResolvedValue(answer(200, [{ id: 1, name: 'Alex' }]))
    await expect(api.get('/members')).resolves.toEqual([{ id: 1, name: 'Alex' }])
    const file = await demoFileName(demoKey('GET', '/members'))
    expect(fetchMock).toHaveBeenCalledWith(`/demo-data/${file}`)
  })

  it('replays a recorded failure with its status and message', async () => {
    fetchMock.mockResolvedValue(answer(404, { detail: 'No such node' }))
    await expect(api.get('/reports/flow?node=x')).rejects.toEqual(new ApiError(404, 'No such node'))
  })

  it('says a request was not recorded instead of failing silently', async () => {
    const info = vi.spyOn(console, 'info').mockImplementation(() => undefined)
    fetchMock.mockResolvedValue(new Response('Not found', { status: 404 }))
    const error = await api.get('/search?q=anything').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).message).toBe(NOT_IN_DEMO)
    expect(info).toHaveBeenCalledWith('[njord demo] not recorded:', demoKey('GET', '/search?q=anything'))
    info.mockRestore()
  })

  it('never leaves the previous answer on screen for a request it does not have', async () => {
    const recorded = await demoFileName(demoKey('GET', '/transactions?limit=50'))
    fetchMock.mockImplementation(async (url: string) => (url.endsWith(recorded) ? answer(200, { total: 1, items: [{ id: 1 }] }) : new Response('', { status: 404 })))
    vi.spyOn(console, 'info').mockImplementation(() => undefined)
    const { result, rerender } = renderHook(({ path }) => useApi<{ total: number }>(path), { initialProps: { path: '/transactions?limit=50' } })
    await waitFor(() => expect(result.current.data).toEqual({ total: 1, items: [{ id: 1 }] }))
    rerender({ path: '/transactions?category=Groceries&limit=50' })
    await waitFor(() => expect(result.current.error).toBe(NOT_IN_DEMO))
    expect(result.current.data).toBeNull()
  })

  it('saves nothing: every write is refused without a request', async () => {
    for (const call of [() => api.post('/goals', { name: 'x' }), () => api.put('/goals/1', {}), () => api.delete('/goals/1'), () => api.upload('/imports', new File(['a'], 'a.csv'))]) {
      const error = await call().catch((e: unknown) => e)
      expect(error).toEqual(new ApiError(403, NOTHING_SAVED))
    }
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('the API client in a normal build', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('still calls the server', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('[]', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await api.get('/members')
    expect(fetchMock).toHaveBeenCalledWith('/api/members', expect.objectContaining({ method: 'GET' }))
  })
})
