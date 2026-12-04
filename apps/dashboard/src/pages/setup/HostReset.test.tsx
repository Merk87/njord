import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import { ThemeProvider } from '../../theme'
import SignedOut from './SignedOut'

const PASSWORD = 'a brand new long password'
const signIns = [
  { user_id: 1, username: 'alex', name: 'Alex' },
  { user_id: 2, username: 'sam', name: 'Sam' },
]

function open() {
  render(
    <ThemeProvider>
      <SignedOut onSignedIn={vi.fn()} />
    </ThemeProvider>,
  )
}

beforeEach(() => {
  vi.mocked(api.get).mockReset()
  vi.mocked(api.put).mockReset()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/setup') return { needed: false }
    if (path === '/host/sign-ins') return signIns
    throw new Error(`unexpected ${path}`)
  })
  vi.mocked(api.put).mockResolvedValue(undefined)
})
afterEach(() => {
  delete window.__NJORD_HOST__
})

describe('A new password on this computer', () => {
  it('is offered only in the desktop app', async () => {
    open()
    await screen.findByRole('heading', { name: 'Sign in to Njord' })
    expect(screen.queryByRole('button', { name: /Set a new one on this computer/ })).not.toBeInTheDocument()
  })

  it('lets someone pick whose password and set a new one, with no sign-in', async () => {
    window.__NJORD_HOST__ = { token: 'app-token' }
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Forgotten a password? Set a new one on this computer' }))
    const dialog = await screen.findByRole('dialog', { name: 'Set a new password' })
    await userEvent.selectOptions(await screen.findByLabelText('Whose password'), '2')
    await userEvent.type(screen.getByLabelText('New password'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type the new password again'), PASSWORD)
    await userEvent.click(screen.getByRole('button', { name: 'Set the new password' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/host/sign-ins/2/password', { password: PASSWORD }))
    expect(await screen.findByText('Sam can sign in with the new password now.')).toBeInTheDocument()
    expect(dialog).toBeInTheDocument()
  })

  it('says what is wrong before sending anything', async () => {
    window.__NJORD_HOST__ = { token: 'app-token' }
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Forgotten a password? Set a new one on this computer' }))
    await screen.findByLabelText('Whose password')
    await userEvent.type(screen.getByLabelText('New password'), 'short')
    await userEvent.click(screen.getByRole('button', { name: 'Set the new password' }))
    expect(await screen.findByText('The password is shorter than 12 characters')).toBeInTheDocument()
    expect(api.put).not.toHaveBeenCalled()
  })
})
