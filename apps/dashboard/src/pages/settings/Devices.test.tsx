import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
vi.mock('../../auth', () => ({
  useAuth: () => ({ state: { status: 'authed', user: { id: 1, username: 'alex', member_id: 1, member_name: 'Alex' } }, signOut: vi.fn() }),
}))
import { api, ApiError } from '../../api/client'
import SettingsPage from './SettingsPage'

const off = { state: 'off', address: null, url: null, address_changed: false, fingerprint: null }
const on = { state: 'on', address: '192.168.1.20', url: 'https://192.168.1.20:8443', address_changed: false, fingerprint: 'ABCD-EF12' }
let sharing: Record<string, unknown> = off

const at = (section = 'devices') => renderAt(<SettingsPage />, `/settings/${section}`, '/settings/:section?')

beforeEach(() => {
  vi.clearAllMocks()
  sharing = off
  window.__NJORD_HOST__ = { token: 'app-token' }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/meta') return metaFixture
    if (path === '/members') return membersFixture
    if (path.startsWith('/close/status')) return {}
    if (path === '/host/sharing') return sharing
    throw new Error(`unexpected ${path}`)
  })
})
afterEach(() => {
  delete window.__NJORD_HOST__
})

describe('Phones and other devices', () => {
  it('is listed only in the desktop app', async () => {
    at('household')
    const nav = await screen.findByRole('navigation', { name: 'Settings' })
    expect(within(nav).getByRole('link', { name: 'Phones and other devices' })).toBeInTheDocument()
  })

  it('is not listed in a browser', async () => {
    delete window.__NJORD_HOST__
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/meta') return metaFixture
      if (path === '/members') return membersFixture
      if (path === '/people') return []
      if (path.startsWith('/close/status')) return {}
      throw new Error(`unexpected ${path}`)
    })
    at('household')
    const nav = await screen.findByRole('navigation', { name: 'Settings' })
    expect(within(nav).queryByRole('link', { name: 'Phones and other devices' })).not.toBeInTheDocument()
  })

  it('says plainly who can reach Njord, and turns sharing on', async () => {
    vi.mocked(api.put).mockResolvedValueOnce(on)
    at()
    expect(await screen.findByText('Off. Only this computer can open Njord.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Turn on sharing' }))
    expect(api.put).toHaveBeenCalledWith('/host/sharing', { on: true })
    expect(await screen.findByText(/On at https:\/\/192\.168\.1\.20:8443/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add a device' })).toBeInTheDocument()
  })

  it('explains why sharing could not start', async () => {
    vi.mocked(api.put).mockRejectedValueOnce(new ApiError(409, 'Njord cannot see this computer’s network.'))
    at()
    await userEvent.click(await screen.findByRole('button', { name: 'Turn on sharing' }))
    expect(await screen.findByText('Njord cannot see this computer’s network.')).toBeInTheDocument()
  })

  it('says when sharing is paused away from home', async () => {
    sharing = { ...off, state: 'paused' }
    at()
    expect(await screen.findByText(/Sharing paused: not on your home network/)).toBeInTheDocument()
  })

  it('adds a device with a QR code, the code to compare and a countdown, and closes it after', async () => {
    sharing = on
    vi.mocked(api.post).mockResolvedValueOnce({
      url: 'http://192.168.1.20:8444/pair/AAAA-BBBB',
      qr_payload: 'http://192.168.1.20:8444/pair/AAAA-BBBB#pin=sha256/x',
      qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
      pin: 'sha256/x',
      fingerprint: 'ABCD-EF12',
      expires_at: new Date(Date.now() + 600_000).toISOString(),
    })
    vi.mocked(api.delete).mockResolvedValueOnce(undefined)
    at()
    await userEvent.click(await screen.findByRole('button', { name: 'Add a device' }))
    expect(api.post).toHaveBeenCalledWith('/host/pairing')
    const dialog = await screen.findByRole('dialog', { name: 'Add a device' })
    const qr = within(dialog).getByRole('img', { name: 'QR code to add a device' })
    expect(qr.getAttribute('src')).toMatch(/^data:image\/svg\+xml/)
    expect(dialog).toHaveTextContent('ABCD-EF12')
    expect(dialog).toHaveTextContent(/Open for (10:00|9:5\d)/)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/host/pairing'))
  })

  it('opens Add a device at once when the menu asks for it', async () => {
    sharing = on
    vi.mocked(api.post).mockResolvedValueOnce({
      url: 'http://192.168.1.20:8444/pair/AAAA-BBBB',
      qr_payload: 'x',
      qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
      pin: 'sha256/x',
      fingerprint: 'ABCD-EF12',
      expires_at: new Date(Date.now() + 600_000).toISOString(),
    })
    at('devices?add=1')
    expect(await screen.findByRole('dialog', { name: 'Add a device' })).toBeInTheDocument()
    expect(api.post).toHaveBeenCalledTimes(1)
  })

  it('turns sharing on and opens Add a device when setup asked for phones', async () => {
    sharing = off
    vi.mocked(api.put).mockResolvedValueOnce(on)
    vi.mocked(api.post).mockResolvedValueOnce({
      url: 'http://192.168.1.20:8444/pair/AAAA-BBBB',
      qr_payload: 'x',
      qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
      pin: 'sha256/x',
      fingerprint: 'ABCD-EF12',
      expires_at: new Date(Date.now() + 600_000).toISOString(),
    })
    at('devices?share=1')
    expect(await screen.findByRole('dialog', { name: 'Add a device' })).toBeInTheDocument()
    expect(api.put).toHaveBeenCalledWith('/host/sharing', { on: true })
    expect(api.put).toHaveBeenCalledTimes(1)
  })

  it('asks to scan again when the computer’s address changed', async () => {
    sharing = { ...on, address_changed: true }
    at()
    expect(await screen.findByText('Your computer’s address changed: scan again on each device.')).toBeInTheDocument()
  })

  it('resets sharing only after asking', async () => {
    sharing = on
    vi.mocked(api.post).mockResolvedValueOnce(undefined)
    at()
    await userEvent.click(await screen.findByRole('button', { name: 'Reset sharing' }))
    expect(api.post).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Reset, every device adds Njord again' }))
    expect(api.post).toHaveBeenCalledWith('/host/sharing/reset')
  })
})
