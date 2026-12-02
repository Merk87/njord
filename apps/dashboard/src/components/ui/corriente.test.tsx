import { fireEvent, render, screen } from '@testing-library/react'
import { AskBar } from './AskBar'
import { Logo } from './Logo'
import { MainNav, TabBar } from './nav'
import { NetWorth } from './NetWorth'
import { SegmentedControl } from './SegmentedControl'

test('segmented control marks the chosen option and reports changes', () => {
  const onChange = vi.fn()
  render(<SegmentedControl label="Period" options={['Month', 'Year']} value="Month" onChange={onChange} />)
  expect(screen.getByRole('group', { name: 'Period' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Month' })).toHaveAttribute('aria-pressed', 'true')
  fireEvent.click(screen.getByRole('button', { name: 'Year' }))
  expect(onChange).toHaveBeenCalledWith('Year')
})

test('main nav marks the current page and shows counts and more', () => {
  render(
    <MainNav
      items={[{ label: 'Overview', href: '/' }, { label: 'Inbox', href: '/inbox', count: 3 }]}
      current="/inbox"
      more={{ href: '/more', count: 7 }}
    />,
  )
  expect(screen.getByRole('link', { name: 'Inbox, 3 new' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByRole('link', { name: 'Overview' })).not.toHaveAttribute('aria-current')
  expect(screen.getByRole('link', { name: '7 more' })).toHaveAttribute('href', '/more')
})

test('tab bar renders one link per destination', () => {
  render(<TabBar items={[{ label: 'Overview', href: '/', icon: <svg /> }, { label: 'Inbox', href: '/inbox', icon: <svg />, count: 2 }]} current="/" />)
  expect(screen.getAllByRole('link')).toHaveLength(2)
  expect(screen.getByRole('link', { name: 'Inbox, 2 new' })).not.toHaveAttribute('aria-current')
  expect(screen.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
})

test('ask bar sends the trimmed question and the chosen suggestion', () => {
  const onAsk = vi.fn()
  render(<AskBar onAsk={onAsk} suggestions={['What did we spend on food?']} />)
  const box = screen.getByRole('searchbox', { name: 'Ask a question' })
  fireEvent.change(box, { target: { value: '  rent this year  ' } })
  fireEvent.submit(box)
  expect(onAsk).toHaveBeenLastCalledWith('rent this year')
  fireEvent.click(screen.getByRole('button', { name: 'What did we spend on food?' }))
  expect(onAsk).toHaveBeenLastCalledWith('What did we spend on food?')
})

test('ask bar ignores an empty question', () => {
  const onAsk = vi.fn()
  render(<AskBar onAsk={onAsk} />)
  fireEvent.submit(screen.getByRole('searchbox'))
  expect(onAsk).not.toHaveBeenCalled()
})

test('net worth formats the figures it is given', () => {
  render(
    <NetWorth
      value={494079}
      date="30 November"
      change={1168}
      changeYear={-2400}
      series={[{ label: 'Dec', value: 480000 }, { label: 'Nov', value: 494079 }]}
      split={{ assets: 689765, owed: 195686, liquid: 103912 }}
    />,
  )
  expect(screen.getByText('£494,079')).toBeInTheDocument()
  expect(screen.getByText('+£1,168 since last month')).toBeInTheDocument()
  expect(screen.getByText('-£2,400 in 12 months')).toBeInTheDocument()
  expect(screen.getByRole('img', { name: 'Net worth over 2 months' })).toBeInTheDocument()
  expect(screen.getByText('£195,686')).toBeInTheDocument()
})

test('logo is one labelled image in each variant', () => {
  const { rerender } = render(<Logo />)
  expect(screen.getByRole('img', { name: 'Njord' })).toBeInTheDocument()
  rerender(<Logo variant="symbol" tone="mono" />)
  expect(screen.getByRole('img', { name: 'Njord' })).toHaveAttribute('viewBox', '12 8 40 48')
  rerender(<Logo variant="icon" title="Njord home" />)
  expect(screen.getByRole('img', { name: 'Njord home' })).toBeInTheDocument()
})
