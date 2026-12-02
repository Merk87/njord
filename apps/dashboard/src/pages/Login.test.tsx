import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn() }, setCsrfToken: vi.fn() }
})

import { api, setCsrfToken } from '../api/client'
import Login from './Login'

const session = {
  user: { id: 1, username: 'alex', member_id: 1, member_name: 'Alex' },
  csrf_token: 'csrf-abc',
}

beforeEach(() => vi.clearAllMocks())

describe('Login', () => {
  it('signs in, stores the CSRF token and reports the user', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(session)
    const onLoggedIn = vi.fn()
    render(<Login onLoggedIn={onLoggedIn} />)
    await userEvent.type(screen.getByLabelText(/username/i), 'alex')
    await userEvent.type(screen.getByLabelText(/password/i), 'secret-password')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => expect(onLoggedIn).toHaveBeenCalledWith(session.user))
    expect(api.post).toHaveBeenCalledWith('/auth/login', { username: 'alex', password: 'secret-password' })
    expect(setCsrfToken).toHaveBeenCalledWith('csrf-abc')
  })

  it('shows the server message without clearing the username', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(401, 'Incorrect username or password'))
    render(<Login onLoggedIn={vi.fn()} />)
    await userEvent.type(screen.getByLabelText(/username/i), 'alex')
    await userEvent.type(screen.getByLabelText(/password/i), 'bad')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That username and password do not match.')
    expect(screen.getByLabelText(/username/i)).toHaveValue('alex')
    expect(screen.getByLabelText(/password/i)).toHaveValue('')
  })

  it('keeps the server’s reason for anything other than a wrong password', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(429, 'Too many attempts. Try again in a minute.'))
    render(<Login onLoggedIn={vi.fn()} />)
    await userEvent.type(screen.getByLabelText(/username/i), 'alex')
    await userEvent.type(screen.getByLabelText(/password/i), 'bad')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many attempts. Try again in a minute.')
    expect(screen.getByRole('img', { name: 'Njord' })).toBeInTheDocument()
  })

  it('does not submit while a request is in flight', async () => {
    let resolve!: (v: typeof session) => void
    vi.mocked(api.post).mockReturnValueOnce(new Promise((r) => (resolve = r)))
    render(<Login onLoggedIn={vi.fn()} />)
    await userEvent.type(screen.getByLabelText(/username/i), 'alex')
    await userEvent.type(screen.getByLabelText(/password/i), 'x')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(screen.getByRole('button', { name: /signing in/i })).toBeDisabled()
    resolve(session)
  })

  it('stops typing at the lengths the server accepts, without restricting characters', () => {
    render(<Login onLoggedIn={vi.fn()} />)
    expect(screen.getByLabelText(/username/i)).toHaveAttribute('maxlength', '100')
    expect(screen.getByLabelText(/password/i)).toHaveAttribute('maxlength', '500')
  })
})
