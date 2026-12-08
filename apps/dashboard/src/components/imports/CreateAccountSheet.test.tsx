import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { InboxProposal, Member } from '../../types'
import { CreateAccountSheet, equalShares } from './CreateAccountSheet'

const proposal: InboxProposal = { institution: 'Northbank', type: 'current', currency: 'GBP', name: 'Northbank ••5678', ref: '20-00-00 12345678' }
const two: Member[] = [{ id: 1, name: 'Alex' }, { id: 2, name: 'Sam' }]
const created = { id: 9, name: 'Northbank ••5678', institution: 'Northbank', type: 'current', currency: 'GBP', status: 'active', owners: [] }

function show(members: Member[] = two, p: InboxProposal = proposal) {
  const onCreated = vi.fn()
  const onClose = vi.fn()
  render(<CreateAccountSheet proposal={p} members={members} fileName="Statement_5678_Nov.pdf" onCreated={onCreated} onClose={onClose} />)
  return { onCreated, onClose }
}
const create = () => userEvent.click(screen.getByRole('button', { name: 'Create' }))

beforeEach(() => vi.clearAllMocks())

describe('equalShares', () => {
  it('sums to 10000 basis points, the remainder on the first person', () => {
    expect(equalShares([1, 2]).map((o) => o.share_bp)).toEqual([5000, 5000])
    expect(equalShares([1, 2, 3]).map((o) => o.share_bp)).toEqual([3334, 3333, 3333])
    expect(equalShares([4]).map((o) => o.share_bp)).toEqual([10000])
  })
})

describe('Create this account', () => {
  it('is prefilled from the file, and says which fields came from it', () => {
    show()
    expect(screen.getByRole('dialog', { name: 'Create this account' })).toBeInTheDocument()
    expect(screen.getByText('Statement_5678_Nov.pdf')).toBeInTheDocument()
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Northbank ••5678')
    expect(screen.getByLabelText(/^Bank/)).toHaveValue('Northbank')
    expect(screen.getByLabelText(/^Currency/)).toHaveValue('GBP')
    expect(screen.getByLabelText(/^Type/)).toHaveValue('current')
    expect(screen.getAllByText('From the file')).toHaveLength(3)
    expect(screen.getByText(/Account ending 5678/)).toBeInTheDocument()
  })

  it('takes a bank name as long as the server keeps one', () => {
    show()
    expect(screen.getByLabelText(/^Bank/)).toHaveAttribute('maxLength', '100')
    expect(screen.getByLabelText(/^Name/)).toHaveAttribute('maxLength', '120')
  })

  it('drops the tag from a field you have changed', async () => {
    show()
    await userEvent.clear(screen.getByLabelText(/^Name/))
    await userEvent.type(screen.getByLabelText(/^Name/), 'Joint Bills')
    expect(screen.getAllByText('From the file')).toHaveLength(2)
  })

  it('shares equally by default and sends the owners in basis points', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(created)
    const { onCreated } = show()
    expect(screen.getByRole('button', { name: 'Shared' })).toHaveAttribute('aria-pressed', 'true')
    await create()
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(created))
    expect(api.post).toHaveBeenCalledWith('/inbox/accounts', {
      name: 'Northbank ••5678', type: 'current', currency: 'GBP', institution: 'Northbank', ref: '20-00-00 12345678',
      owners: [{ member_id: 1, share_bp: 5000 }, { member_id: 2, share_bp: 5000 }],
    })
  })

  it('splits three people 3334, 3333, 3333', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(created)
    show([...two, { id: 3, name: 'Jo' }])
    await create()
    const body = vi.mocked(api.post).mock.calls[0][1] as { owners: { share_bp: number }[] }
    expect(body.owners.map((o) => o.share_bp)).toEqual([3334, 3333, 3333])
  })

  it('sends one person as the only owner when chosen', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(created)
    show()
    await userEvent.click(screen.getByRole('button', { name: 'Sam' }))
    await create()
    const body = vi.mocked(api.post).mock.calls[0][1] as { owners: unknown }
    expect(body.owners).toEqual([{ member_id: 2, share_bp: 10000 }])
  })

  it.each([['cash_isa', 'An ISA belongs to one person, so it cannot be shared.'], ['stocks_isa', 'An ISA belongs to one person, so it cannot be shared.'], ['pension', 'A pension belongs to one person, so it cannot be shared.']])(
    'allows one owner only for %s',
    async (type, why) => {
      vi.mocked(api.post).mockResolvedValueOnce(created)
      show()
      await userEvent.selectOptions(screen.getByLabelText(/^Type/), type)
      expect(screen.getByRole('button', { name: 'Shared' })).toBeDisabled()
      expect(screen.getByText(why)).toBeInTheDocument()
      // Nobody is picked for you: the person has to be chosen.
      expect(screen.getByRole('button', { name: 'Create' })).toBeDisabled()
      await userEvent.click(screen.getByRole('button', { name: 'Alex' }))
      await create()
      expect(api.post).toHaveBeenCalledWith('/inbox/accounts', expect.objectContaining({ type, owners: [{ member_id: 1, share_bp: 10000 }] }))
    },
  )

  it('switches Shared off when the type changes to an ISA while it is chosen', async () => {
    show()
    expect(screen.getByRole('button', { name: 'Shared' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.selectOptions(screen.getByLabelText(/^Type/), 'cash_isa')
    expect(screen.getByRole('button', { name: 'Shared' })).toHaveAttribute('aria-pressed', 'false')
    await userEvent.selectOptions(screen.getByLabelText(/^Type/), 'current')
    expect(screen.queryByText(/cannot be shared/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Shared' })).toBeEnabled()
  })

  it('shows the 409 message beside the name and keeps the sheet open', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Northbank already has an account called Joint Bills'))
    const { onCreated, onClose } = show()
    await create()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Northbank already has an account called Joint Bills')
    expect(alert).toHaveTextContent('Choose another name, or pick Northbank ••5678 under “It’s one I have”.')
    expect(screen.getByLabelText(/^Name/)).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText(/^Name/)).toHaveAccessibleDescription(/already has an account/)
    expect(onCreated).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('cannot be created without a name or a bank, and closes on Cancel', async () => {
    const { onClose } = show()
    await userEvent.clear(screen.getByLabelText(/^Name/))
    expect(screen.getByRole('button', { name: 'Create' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalled()
  })
})
