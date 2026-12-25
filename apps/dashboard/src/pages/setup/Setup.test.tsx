import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() }, setCsrfToken: vi.fn() }
})
import { api, ApiError, setCsrfToken } from '../../api/client'
import { ThemeProvider } from '../../theme'
import Setup from './Setup'
import SignedOut from './SignedOut'

const PASSWORD = 'a long enough password'
const user = { id: 1, username: 'priya', member_id: 1, member_name: 'Priya' }

function open() {
  const onDone = vi.fn()
  const onSignIn = vi.fn()
  render(
    <ThemeProvider>
      <Setup onDone={onDone} onSignIn={onSignIn} />
    </ThemeProvider>,
  )
  return { onDone, onSignIn }
}

async function throughCode() {
  await userEvent.type(screen.getByLabelText('Setup code'), '7kq4-m2xp')
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  await screen.findByRole('heading', { name: 'Who shares the money?' })
}

async function throughHousehold(names = ['Priya', 'Tom', 'Ines']) {
  for (let i = 0; i < names.length; i++) {
    if (i > 0) await userEvent.click(screen.getByRole('button', { name: '+ Add a person' }))
    await userEvent.type(screen.getByLabelText(`Person ${i + 1}`), names[i])
  }
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  await screen.findByRole('heading', { name: 'Your sign-in' })
}

describe('Setting Njord up', () => {
  beforeEach(() => {
    vi.mocked(api.post).mockReset()
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path === '/setup/check') return undefined
      if (path === '/setup') return { user, csrf_token: 'csrf' }
      throw new Error(`unexpected ${path}`)
    })
  })

  it('asks for the code from the terminal and says plainly when it is wrong, keeping what was typed', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(403, 'That setup code is not right'))
    open()
    expect(screen.getByText(/printed a one-time code in its terminal/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Setup code'), '7KQ4-M2XQ')
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That is not the setup code. Check the line in the terminal and try again.')
    expect(screen.getByLabelText('Setup code')).toHaveValue('7KQ4-M2XQ')
    expect(screen.getByLabelText('Setup code')).toHaveAttribute('aria-invalid', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { name: 'Who shares the money?' })).toBeInTheDocument()
    expect(api.post).toHaveBeenLastCalledWith('/setup/check', { code: '7KQ4-M2XQ' })
  })

  it('in the desktop app, takes the code from the computer itself and skips the code step', async () => {
    window.__NJORD_HOST__ = { token: 'app-token' }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/host/setup-code') return { code: '7KQ4-M2XP' }
      throw new Error(`unexpected ${path}`)
    })
    try {
      const { onDone } = open()
      expect(await screen.findByRole('heading', { name: 'Who shares the money?' })).toBeInTheDocument()
      expect(screen.getByText('This computer set Njord up for you.')).toBeInTheDocument()
      expect(screen.queryByLabelText('Setup code')).not.toBeInTheDocument()
      await throughHousehold(['Priya'])
      await userEvent.type(screen.getByLabelText('Password'), PASSWORD)
      await userEvent.type(screen.getByLabelText('Type the password again'), PASSWORD)
      await userEvent.click(screen.getByRole('button', { name: 'Create my sign-in' }))
      await screen.findByRole('heading', { name: 'Finishing touches' })
      await userEvent.click(screen.getByRole('button', { name: 'Finish setup' }))
      await waitFor(() => expect(onDone).toHaveBeenCalled())
      const setup = vi.mocked(api.post).mock.calls.find((c) => c[0] === '/setup')
      expect(setup?.[1]).toMatchObject({ code: '7KQ4-M2XP' })
    } finally {
      delete window.__NJORD_HOST__
    }
  })

  it('in the desktop app, asks whether phones at home may open Njord, and only this computer by default', async () => {
    window.__NJORD_HOST__ = { token: 'app-token' }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/host/setup-code') return { code: '7KQ4-M2XP' }
      throw new Error(`unexpected ${path}`)
    })
    vi.mocked(api.post).mockResolvedValue({ user, csrf_token: 'c' })
    try {
      const finish = async (choice?: string) => {
        const { onDone } = open()
        await screen.findByRole('heading', { name: 'Who shares the money?' })
        await throughHousehold(['Priya'])
        await userEvent.type(screen.getByLabelText('Password'), PASSWORD)
        await userEvent.type(screen.getByLabelText('Type the password again'), PASSWORD)
        await userEvent.click(screen.getByRole('button', { name: 'Create my sign-in' }))
        await screen.findByRole('heading', { name: 'Finishing touches' })
        const group = screen.getByRole('group', { name: 'Who can open Njord' })
        expect(within(group).getByRole('button', { name: 'Only this computer' })).toHaveAttribute('aria-pressed', 'true')
        if (choice) await userEvent.click(within(group).getByRole('button', { name: choice }))
        await userEvent.click(screen.getByRole('button', { name: 'Finish setup' }))
        await waitFor(() => expect(onDone).toHaveBeenCalled())
        return onDone
      }
      // Without phones the next page is Start with your statements; with phones, Phones and other devices first.
      expect((await finish()).mock.calls[0][1]).toBe('/start')
      document.body.innerHTML = ''
      expect((await finish('Phones at home too')).mock.calls[0][1]).toBe('/settings/devices?share=1')
    } finally {
      delete window.__NJORD_HOST__
    }
  })

  it('outside the desktop app, does not ask about phones', async () => {
    open()
    await throughCode()
    await throughHousehold(['Priya'])
    await userEvent.type(screen.getByLabelText('Password'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type the password again'), PASSWORD)
    await userEvent.click(screen.getByRole('button', { name: 'Create my sign-in' }))
    await screen.findByRole('heading', { name: 'Finishing touches' })
    expect(screen.queryByRole('group', { name: 'Who can open Njord' })).not.toBeInTheDocument()
  })

  it('takes any number of people, never an empty row, and shows how they will appear', async () => {
    open()
    await throughCode()
    expect(screen.getByRole('button', { name: 'Remove person 1' })).toBeDisabled()
    expect(screen.getByText('A household needs at least one person.')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Person 1'), 'Priya')
    await userEvent.click(screen.getByRole('button', { name: '+ Add a person' }))
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Give person 2 a name, or remove them.')
    await userEvent.type(screen.getByLabelText('Person 2'), 'priya')
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Two people are called priya')
    await userEvent.clear(screen.getByLabelText('Person 2'))
    await userEvent.type(screen.getByLabelText('Person 2'), 'Tom')
    expect(screen.getByText('How they will appear across Njord').parentElement).toHaveTextContent('HouseholdPPriyaTTom')
  })

  it('suggests a username from who you are and gathers every problem at the top', async () => {
    open()
    await throughCode()
    await throughHousehold()
    expect(screen.getByLabelText('Username')).toHaveValue('priya')
    await userEvent.click(screen.getByRole('radio', { name: /Tom/ }))
    expect(screen.getByLabelText('Username')).toHaveValue('tom')
    await userEvent.type(screen.getByLabelText('Password'), 'too short')
    await userEvent.type(screen.getByLabelText('Type the password again'), 'not the same')
    expect(screen.getByText('9 of 12 characters')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Create my sign-in' }))
    const summary = await screen.findByText('Two things to fix before you continue')
    expect(summary.parentElement).toHaveFocus()
    expect(within(summary.parentElement!).getAllByRole('link').map((l) => l.textContent)).toEqual([
      'The password is shorter than 12 characters',
      'The two passwords do not match',
    ])
    expect(screen.getByText('Njord cannot recover this password.')).toBeInTheDocument()
  })

  it('setup without phones goes to /start: finishes with the currency and signs you in; the demo is a link to the website', async () => {
    const { onDone } = open()
    await throughCode()
    await throughHousehold()
    await userEvent.type(screen.getByLabelText('Password'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type the password again'), PASSWORD)
    expect(screen.getByText(`${PASSWORD.length} characters, enough`)).toBeInTheDocument()
    expect(screen.getByText('Both match')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Create my sign-in' }))
    await screen.findByRole('heading', { name: 'Finishing touches' })
    expect(screen.getByRole('link', { name: 'Open the demo in a new tab' })).toHaveAttribute('target', '_blank')
    await userEvent.selectOptions(screen.getByLabelText('Reporting currency'), 'EUR')
    await userEvent.click(screen.getByRole('button', { name: 'Finish setup' }))
    await waitFor(() => expect(onDone).toHaveBeenCalledWith(user, '/start'))
    expect(api.post).toHaveBeenLastCalledWith('/setup', {
      code: '7kq4-m2xp',
      people: ['Priya', 'Tom', 'Ines'],
      me: 0,
      username: 'priya',
      password: PASSWORD,
      currency: 'EUR',
    })
    expect(setCsrfToken).toHaveBeenCalledWith('csrf')
  })

  it('says when someone else finished setup, with a way to sign in', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Njord is already set up: sign in instead'))
    const { onSignIn } = open()
    await userEvent.type(screen.getByLabelText('Setup code'), '7KQ4-M2XP')
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { name: 'Njord is already set up' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Go to sign in' }))
    expect(onSignIn).toHaveBeenCalled()
  })

  it('says when the server stops answering, keeps what was typed and tries again', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    open()
    await userEvent.type(screen.getByLabelText('Setup code'), '7KQ4-M2XP')
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { name: 'Could not reach Njord' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Who shares the money?' })).toBeInTheDocument()
  })
})

describe('Signed out', () => {
  it('opens setup on a new install and the sign-in everywhere else', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ needed: true })
    const { unmount } = render(<ThemeProvider><SignedOut onSignedIn={vi.fn()} /></ThemeProvider>)
    expect(await screen.findByRole('heading', { name: 'Enter the setup code' })).toBeInTheDocument()
    unmount()
    vi.mocked(api.get).mockResolvedValueOnce({ needed: false })
    render(<ThemeProvider><SignedOut onSignedIn={vi.fn()} /></ThemeProvider>)
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })
})
