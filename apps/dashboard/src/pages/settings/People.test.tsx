import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
vi.mock('../../auth', () => ({
  useAuth: () => ({ state: { status: 'authed', user: { id: 1, username: 'priya', member_id: 1, member_name: 'Priya' } }, signOut: vi.fn() }),
}))
import { api, ApiError } from '../../api/client'
import { HouseholdPeople } from './People'
import { SignInSecurity } from './Security'

const PASSWORD = 'a long enough password'
const people = [
  { id: 1, name: 'Priya', sign_in: { id: 1, username: 'priya' }, accounts: 6, flows: 0 },
  { id: 2, name: 'Tom', sign_in: { id: 2, username: 'tom' }, accounts: 4, flows: 0 },
  { id: 3, name: 'Ines', sign_in: null, accounts: 0, flows: 0 },
]

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/people') return people
    if (path === '/members') return people.map(({ id, name }) => ({ id, name }))
    if (path === '/meta') return { is_demo: false, reporting_currency: 'GBP', version: '0.1.0' }
    if (path.startsWith('/close/status')) return {}
    throw new Error(`unexpected ${path}`)
  })
  vi.mocked(api.post).mockResolvedValue({})
  vi.mocked(api.put).mockResolvedValue(undefined)
  vi.mocked(api.delete).mockResolvedValue(undefined)
})

const row = async (name: string) => (await screen.findByRole('button', { name: `Edit ${name}` })).closest('li') as HTMLElement

describe('Household and people', () => {
  it('lists everyone with their sign-in and what they own, and who you are', async () => {
    renderAt(<HouseholdPeople />)
    expect(await screen.findByText('3 people, 2 with a sign-in')).toBeInTheDocument()
    expect(within(await row('Priya')).getByText('You')).toBeInTheDocument()
    expect(within(await row('Priya')).getByText('Signs in as priya · owns or shares 6 accounts')).toBeInTheDocument()
    expect(within(await row('Ines')).getByText('No sign-in · owns nothing yet')).toBeInTheDocument()
  })

  it('gives a person a sign-in with a username from their name and a password typed twice', async () => {
    renderAt(<HouseholdPeople />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Ines' }))
    await userEvent.click(screen.getByRole('button', { name: 'Give Ines a sign-in' }))
    const form = screen.getByRole('form', { name: 'Give Ines a sign-in' })
    expect(within(form).getByLabelText('Username')).toHaveValue('ines')
    await userEvent.type(within(form).getByLabelText('Password for Ines'), PASSWORD)
    await userEvent.type(within(form).getByLabelText('Type it again'), PASSWORD)
    await userEvent.click(within(form).getByRole('button', { name: 'Create Ines’s sign-in' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/users', { member_id: 3, username: 'ines', password: PASSWORD }))
    expect(await screen.findByRole('status')).toHaveTextContent('Ines can now sign in as ines.')
  })

  it('gives someone who lost theirs a new password, but sends you to Sign-in and security for yours', async () => {
    renderAt(<HouseholdPeople />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Tom' }))
    await userEvent.click(screen.getByRole('button', { name: 'Give Tom a new password' }))
    await userEvent.type(screen.getByLabelText('New password for Tom'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type it again'), PASSWORD)
    await userEvent.click(screen.getByRole('button', { name: 'Set Tom’s new password' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/users/2/password', { new: PASSWORD }))
    await userEvent.click(screen.getByRole('button', { name: 'Edit Priya' }))
    expect(screen.getByRole('link', { name: 'Sign-in and security' })).toHaveAttribute('href', '/settings/security')
  })

  it('says why someone who owns accounts cannot be removed, and removes someone who owns nothing after asking', async () => {
    renderAt(<HouseholdPeople />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Tom' }))
    expect(screen.getByText(/Tom owns or shares 4 accounts, so they cannot be removed/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove Tom' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Edit Ines' }))
    await userEvent.click(screen.getByRole('button', { name: 'Remove Ines' }))
    expect(screen.getByText('They own nothing, so no money changes. People after them in the list move up one colour.')).toBeInTheDocument()
    expect(api.delete).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Remove Ines' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/members/3'))
  })

  it('adds a person and says which colour they will be', async () => {
    renderAt(<HouseholdPeople />)
    await userEvent.click(await screen.findByRole('button', { name: '+ Add a person' }))
    await userEvent.type(screen.getByLabelText('New person’s name'), 'Rafa')
    expect(screen.getByText(/Rafa will be colour 4/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/members', { name: 'Rafa' }))
  })

  it('shows the server’s reason when a change is refused', async () => {
    vi.mocked(api.put).mockRejectedValueOnce(new ApiError(422, 'Tom is already in the household'))
    renderAt(<HouseholdPeople />)
    await userEvent.click(await screen.findByRole('button', { name: 'Edit Ines' }))
    await userEvent.clear(screen.getByLabelText('Name of Ines'))
    await userEvent.type(screen.getByLabelText('Name of Ines'), 'Tom')
    await userEvent.click(screen.getByRole('button', { name: 'Save name' }))
    expect(await screen.findByText('Tom is already in the household')).toBeInTheDocument()
  })
})

describe('Sign-in and security', () => {
  it('changes your password with the current one and says other browsers are signed out', async () => {
    renderAt(<SignInSecurity />)
    expect(await screen.findByText('Signed in as priya on this browser')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Current password'), 'the old password here')
    await userEvent.type(screen.getByLabelText('New password'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type the new password again'), PASSWORD)
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/auth/password', { current: 'the old password here', new: PASSWORD }))
    expect(await screen.findByRole('status')).toHaveTextContent('Other browsers signed in as you have been signed out.')
  })

  it('says when the current password is wrong, under that field', async () => {
    vi.mocked(api.put).mockRejectedValueOnce(new ApiError(403, 'The current password is not right'))
    renderAt(<SignInSecurity />)
    await userEvent.type(await screen.findByLabelText('Current password'), 'not it at all')
    await userEvent.type(screen.getByLabelText('New password'), PASSWORD)
    await userEvent.type(screen.getByLabelText('Type the new password again'), PASSWORD)
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByText('That is not your current password')).toBeInTheDocument()
    expect(screen.getByLabelText('Current password')).toHaveAttribute('aria-invalid', 'true')
  })
})
