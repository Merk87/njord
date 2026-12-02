import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  AttentionBanner,
  EmptyState,
  ErrorState,
  Meter,
  MoneyRow,
  OwnerDots,
  PeriodBar,
  PersonSwitch,
  RingProgress,
  Skeleton,
  Stepper,
  Tabs,
  Toggle,
  Trail,
} from './index'

const members = [
  { id: 1, name: 'Alex' },
  { id: 2, name: 'Sam' },
]

describe('Tabs', () => {
  function Account() {
    const [tab, setTab] = useState('activity')
    return (
      <Tabs
        label="Account sections"
        tabs={[{ id: 'activity', label: 'Activity', count: 2 }, { id: 'balances', label: 'Balances' }, { id: 'details', label: 'Details' }]}
        value={tab}
        onChange={setTab}
      >
        {(id) => <p>panel {id}</p>}
      </Tabs>
    )
  }

  it('follows the WAI-ARIA tabs pattern', () => {
    render(<Account />)
    const list = screen.getByRole('tablist', { name: 'Account sections' })
    const tabs = within(list).getAllByRole('tab')
    expect(tabs).toHaveLength(3)
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true')
    expect(tabs[0]).toHaveAttribute('tabindex', '0')
    expect(tabs[1]).toHaveAttribute('tabindex', '-1')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel activity')
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', tabs[0].id)
    expect(tabs[0]).toHaveAccessibleName('Activity, 2')
  })

  it('moves with the arrow keys, Home and End, and wraps', async () => {
    render(<Account />)
    const tabs = screen.getAllByRole('tab')
    tabs[0].focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'Balances' })).toHaveFocus()
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel balances')
    await userEvent.keyboard('{End}')
    expect(screen.getByRole('tab', { name: 'Details' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /Activity/ })).toHaveFocus()
    await userEvent.keyboard('{ArrowLeft}{Home}')
    expect(screen.getByRole('tab', { name: /Activity/ })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('Toggle', () => {
  it('is a switch with its label on the left', async () => {
    const onChange = vi.fn()
    render(<Toggle label="Counts" checked onChange={onChange} />)
    const sw = screen.getByRole('switch', { name: 'Counts' })
    expect(sw).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(sw)
    expect(onChange).toHaveBeenCalledWith(false)
  })
})

describe('Stepper', () => {
  const steps = [
    { id: '1', title: 'Add statements', detail: '3 files added', state: 'done' as const },
    { id: '2', title: 'Check what is new', detail: '91 new', state: 'current' as const },
    { id: '3', title: 'Type the rest', detail: '', state: 'todo' as const },
    { id: '4', title: 'See November', detail: '', state: 'todo' as const },
  ]

  it('lists the steps as links with the current one marked', () => {
    render(<Stepper label="Close November" steps={steps} current="2" hrefFor={(id) => `?step=${id}`} />)
    const nav = screen.getByRole('navigation', { name: 'Close November' })
    const links = within(nav).getAllByRole('link')
    expect(links).toHaveLength(4)
    expect(links[1]).toHaveAttribute('aria-current', 'step')
    expect(links[0]).toHaveAttribute('href', '?step=1')
    expect(links[0]).toHaveTextContent(/Done/)
    expect(links[0]).toHaveTextContent('3 files added')
  })

  it('shows "Step 2 of 4" and a progress bar on compact screens', () => {
    render(<Stepper label="Close November" steps={steps} current="2" hrefFor={(id) => `?step=${id}`} compact />)
    expect(screen.getByText('Step 2 of 4')).toBeInTheDocument()
    const bar = screen.getByRole('progressbar', { name: 'Close November' })
    expect(bar).toHaveAttribute('aria-valuenow', '2')
    expect(bar).toHaveAttribute('aria-valuemax', '4')
  })
})

describe('Trail', () => {
  it('shows each level with its total and marks the last as current', async () => {
    const onSelect = vi.fn()
    render(
      <Trail
        currency="GBP"
        items={[
          { id: '', label: 'All money', value_minor: 735000 },
          { id: 'grp:everyday', label: 'Everyday spending', value_minor: 169200 },
          { id: 'dst:everyday:Food', label: 'Food', value_minor: 61200 },
        ]}
        onSelect={onSelect}
      />,
    )
    const nav = screen.getByRole('navigation', { name: 'Trail' })
    expect(within(nav).getByText('Food').closest('[aria-current]')).toHaveAttribute('aria-current', 'page')
    await userEvent.click(within(nav).getByRole('button', { name: /Everyday spending £1,692/ }))
    expect(onSelect).toHaveBeenCalledWith('grp:everyday')
    expect(within(nav).queryByRole('button', { name: /Food/ })).not.toBeInTheDocument()
  })
})

describe('PeriodBar', () => {
  it('has labelled previous and next buttons and a month or year switch', async () => {
    const onPrevious = vi.fn()
    const onMode = vi.fn()
    render(<PeriodBar label="November 2026" onPrevious={onPrevious} onNext={() => {}} canNext={false} mode="month" onMode={onMode} />)
    await userEvent.click(screen.getByRole('button', { name: 'Previous month' }))
    expect(onPrevious).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Next month' })).toBeDisabled()
    expect(screen.getByText('November 2026')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Last 12 months' }))
    expect(onMode).toHaveBeenCalledWith('year')
    expect(screen.getByRole('button', { name: 'Month' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('PersonSwitch', () => {
  it('is a segmented control of the household and each person', async () => {
    const onChange = vi.fn()
    render(<PersonSwitch members={members} value="household" onChange={onChange} />)
    const group = screen.getByRole('group', { name: 'Whose money' })
    expect(within(group).getByRole('button', { name: 'Household' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(within(group).getByRole('button', { name: 'Sam' }))
    expect(onChange).toHaveBeenCalledWith('member:2')
  })

  it('is a chip with a menu on compact screens', async () => {
    const onChange = vi.fn()
    render(<PersonSwitch members={members} value="member:1" onChange={onChange} variant="chip" />)
    const chip = screen.getByRole('button', { name: 'Whose money: Alex' })
    expect(chip).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(chip)
    const menu = screen.getByRole('menu')
    expect(within(menu).getByRole('menuitemradio', { name: 'Alex' })).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(within(menu).getByRole('menuitemradio', { name: 'Household' }))
    expect(onChange).toHaveBeenCalledWith('household')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('closes the menu with Escape and gives focus back to the chip', async () => {
    render(<PersonSwitch members={members} value="household" onChange={() => {}} variant="chip" />)
    const chip = screen.getByRole('button', { name: 'Whose money: Household' })
    await userEvent.click(chip)
    expect(screen.getByRole('menuitemradio', { name: 'Household' })).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}')
    expect(screen.getByRole('menuitemradio', { name: 'Alex' })).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(chip).toHaveFocus()
  })
})

describe('AttentionBanner', () => {
  beforeEach(() => sessionStorage.clear())

  it('says how many things need the person, what they are, and links to the fix', () => {
    render(
      <AttentionBanner
        items={['Sam Current has no November statement yet', 'the USD rate is 9 days old']}
        action={{ label: 'Close November', href: '/inbox' }}
      />,
    )
    const banner = screen.getByRole('region', { name: 'Things that need you' })
    expect(banner).toHaveTextContent('2 things need you.')
    expect(banner).toHaveTextContent('Sam Current has no November statement yet, and the USD rate is 9 days old.')
    expect(within(banner).getByRole('link', { name: 'Close November' })).toHaveAttribute('href', '/inbox')
  })

  it('can be dismissed for the session', async () => {
    const { unmount } = render(<AttentionBanner items={['one thing']} action={{ label: 'Fix', href: '/x' }} />)
    expect(screen.getByText(/1 thing needs you\./)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByRole('region', { name: 'Things that need you' })).not.toBeInTheDocument()
    unmount()
    render(<AttentionBanner items={['one thing']} action={{ label: 'Fix', href: '/x' }} />)
    expect(screen.queryByRole('region', { name: 'Things that need you' })).not.toBeInTheDocument()
  })

  it('shows nothing when nothing needs the person', () => {
    const { container } = render(<AttentionBanner items={[]} action={{ label: 'Fix', href: '/x' }} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe('MoneyRow', () => {
  it('makes the whole row one link with the amount at the end', () => {
    render(<MoneyRow href="/accounts/3" title="Joint Savings" secondary="Harbour Savings" amount="£23,958.00" chevron />)
    const link = screen.getByRole('link', { name: /Joint Savings/ })
    expect(link).toHaveAttribute('href', '/accounts/3')
    expect(link).toHaveTextContent('Harbour Savings')
    expect(within(link).getByText('£23,958.00')).toHaveClass('figure')
  })
})

describe('OwnerDots', () => {
  it('shows each owner as an initial and says the shares in words', () => {
    render(
      <OwnerDots
        members={members}
        owners={[
          { member_id: 1, member_name: 'Alex', share_bp: 6000 },
          { member_id: 2, member_name: 'Sam', share_bp: 4000 },
        ]}
      />,
    )
    const dots = screen.getByRole('img', { name: 'Alex 60%, Sam 40%' })
    expect(dots).toHaveTextContent('AS')
  })
})

describe('Meter', () => {
  it('exposes the value, the maximum and the usual amount', () => {
    render(<Meter label="Food" value={61200} max={100000} usual={56000} valueText="£612, £52 more than usual" />)
    const meter = screen.getByRole('meter', { name: 'Food' })
    expect(meter).toHaveAttribute('aria-valuenow', '61200')
    expect(meter).toHaveAttribute('aria-valuemax', '100000')
    expect(meter).toHaveAttribute('aria-valuetext', '£612, £52 more than usual')
    expect(screen.getByTestId('usual-tick')).toHaveStyle({ left: '56%' })
  })

  it('never draws past its track', () => {
    render(<Meter label="Kids" value={300} max={100} />)
    expect(screen.getByTestId('meter-fill')).toHaveStyle({ width: '100%' })
  })
})

describe('RingProgress', () => {
  it('reads as a sentence and shows done over total', () => {
    render(<RingProgress done={4} total={7} label="accounts up to date" />)
    const ring = screen.getByRole('img', { name: '4 of 7 accounts up to date' })
    expect(ring).toHaveTextContent('4/7')
  })
})

describe('states', () => {
  it('skeletons are hidden from assistive technology', () => {
    const { container } = render(<Skeleton className="h-6 w-20" />)
    expect(container.firstChild).toHaveAttribute('aria-hidden', 'true')
  })

  it('an empty state says why and offers one fix', async () => {
    const onClick = vi.fn()
    render(<EmptyState action={{ label: 'Add a statement', onClick }}>No transactions in November yet.</EmptyState>)
    expect(screen.getByText('No transactions in November yet.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add a statement' }))
    expect(onClick).toHaveBeenCalled()
  })

  it('an error state offers to try again', () => {
    const onRetry = vi.fn()
    render(<ErrorState onRetry={onRetry} />)
    expect(screen.getByText('Could not load this.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalled()
  })
})
