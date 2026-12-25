import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, activity, api, setCsrfToken, setUnauthorizedHandler } from './client'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  fetchMock = vi.fn(async () => json({ ok: true }))
  vi.stubGlobal('fetch', fetchMock)
  setCsrfToken('tok-123')
  setUnauthorizedHandler(null)
})
afterEach(() => vi.unstubAllGlobals())

describe('api client', () => {
  it('shows the desktop app’s token only to the host routes, and only inside the app', async () => {
    await api.get('/host/sharing')
    expect(new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers).get('X-Njord-Host')).toBeNull()
    window.__NJORD_HOST__ = { token: 'app-token' }
    try {
      await api.get('/host/sharing')
      await api.get('/accounts')
      const headers = fetchMock.mock.calls.map((c) => new Headers((c[1] as RequestInit).headers))
      expect(headers[1].get('X-Njord-Host')).toBe('app-token')
      expect(headers[2].get('X-Njord-Host')).toBeNull()
    } finally {
      delete window.__NJORD_HOST__
    }
  })

  it('sends the CSRF header on writes but not on reads', async () => {
    await api.get('/accounts')
    await api.post('/accounts', { a: 1 })
    await api.put('/accounts/1/owners', { b: 2 })
    await api.delete('/snapshots/1')
    const headers = fetchMock.mock.calls.map((c) => new Headers((c[1] as RequestInit).headers))
    expect(headers[0].get('X-CSRF-Token')).toBeNull()
    expect(headers[1].get('X-CSRF-Token')).toBe('tok-123')
    expect(headers[2].get('X-CSRF-Token')).toBe('tok-123')
    expect(headers[3].get('X-CSRF-Token')).toBe('tok-123')
    expect((fetchMock.mock.calls[3][1] as RequestInit).method).toBe('DELETE')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/accounts')
  })

  it('serialises JSON bodies and uploads files as multipart without a forced content type', async () => {
    await api.post('/snapshots', { amount: '1.00' })
    const post = fetchMock.mock.calls[0][1] as RequestInit
    expect(post.body).toBe('{"amount":"1.00"}')
    expect(new Headers(post.headers).get('Content-Type')).toBe('application/json')
    await api.upload('/imports/snapshots/preview', new File(['a'], 'a.csv'))
    const up = fetchMock.mock.calls[1][1] as RequestInit
    expect(up.body).toBeInstanceOf(FormData)
    expect(new Headers(up.headers).get('Content-Type')).toBeNull()
    expect(new Headers(up.headers).get('X-CSRF-Token')).toBe('tok-123')
  })

  it('turns error responses into ApiError carrying the server message', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'shares must total 10000' }, 422))
    await expect(api.post('/accounts', {})).rejects.toMatchObject({
      status: 422,
      message: 'shares must total 10000',
    })
    fetchMock.mockResolvedValueOnce(new Response('boom', { status: 500 }))
    await expect(api.get('/x')).rejects.toBeInstanceOf(ApiError)
  })

  it('calls the unauthorized handler on 401', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValueOnce(json({ detail: 'Not signed in' }, 401))
    await expect(api.get('/accounts')).rejects.toMatchObject({ status: 401 })
    expect(handler).toHaveBeenCalledOnce()
  })

  it('handles 204 responses', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await expect(api.post('/auth/logout')).resolves.toBeUndefined()
  })
})

// What the activity bar reads: a request counts as slow once it has been out for a moment, so
// quick ones never flash anything.
describe('activity', () => {
  afterEach(() => vi.useRealTimers())

  it('turns slow only after a request has been out for 300ms, and back when it ends', async () => {
    vi.useFakeTimers()
    let answer!: (r: Response) => void
    fetchMock.mockImplementationOnce(() => new Promise<Response>((r) => (answer = r)))
    const seen: boolean[] = []
    const stop = activity.subscribe(() => seen.push(activity.slow()))
    const call = api.post('/inbox/commit', {})
    await vi.advanceTimersByTimeAsync(299)
    expect(activity.slow()).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    expect(activity.slow()).toBe(true)
    answer(json({ ok: true }))
    await call
    expect(activity.slow()).toBe(false)
    expect(seen).toEqual([true, false])
    stop()
  })

  it('never turns slow for a request that answers quickly, and ends even when it fails', async () => {
    vi.useFakeTimers()
    fetchMock.mockImplementationOnce(async () => json({ detail: 'nope' }, 400))
    await expect(api.get('/accounts')).rejects.toBeInstanceOf(ApiError)
    await vi.advanceTimersByTimeAsync(1000)
    expect(activity.slow()).toBe(false)
  })

  it('stays slow while any of several requests is still out', async () => {
    vi.useFakeTimers()
    const answers: ((r: Response) => void)[] = []
    fetchMock.mockImplementation(() => new Promise<Response>((r) => answers.push(r)))
    const first = api.get('/a')
    const second = api.get('/b')
    await vi.advanceTimersByTimeAsync(300)
    answers[0](json({}))
    await first
    expect(activity.slow()).toBe(true)
    answers[1](json({}))
    await second
    expect(activity.slow()).toBe(false)
  })
})
