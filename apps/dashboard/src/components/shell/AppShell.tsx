import type { ReactNode } from 'react'
import { useLocation } from 'react-router'
import { DEMO_BANNER, isDemo } from '../../demo/mode'
import { Logo, MainNav, TabBar } from '../ui'
import { toDoCount, useHousehold } from '../../lib/household'
import { isWide, useSizeClass } from '../../lib/useUrlState'
import { AccountsIcon, GearIcon, HomeIcon, InboxIcon, MoreIcon, TransactionsIcon } from './icons'
import { ActivityBar, useSlowActivity } from './ActivityBar'
import { PersonSwitchConnected } from './PageHeader'
import { RouterLink } from './RouterLink'

// Which primary destination a path belongs to. Money flow sits under Overview; the old pages sit
// under the screens that replace them.
export function sectionOf(path: string): string {
  const first = '/' + (path.split('/')[1] ?? '')
  if (first === '/' || first === '/flow') return '/'
  if (first === '/checkin' || first === '/imports') return '/inbox'
  if (['/snapshots', '/mortgages', '/savings'].includes(first)) return '/accounts'
  if (first === '/cashplan') return '/cash-plan'
  return first
}

// Pages where the person switch applies. Cash plan and Plan are household only.
const PERSON_PAGES = ['/', '/flow', '/accounts', '/transactions']
const usesPerson = (path: string) => PERSON_PAGES.includes(path) || path === '/transactions/spending'

// The public demo says what it is on every page.
function DemoBanner() {
  return (
    <div role="note" aria-label="Demo" className="bg-surface-2 px-4 py-2 text-center text-sm text-ink">
      {DEMO_BANNER}{' '}
      <a href="https://github.com/Merk87/njord" className="font-semibold underline underline-offset-2 hover:text-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
        Get Njord on GitHub
      </a>
    </div>
  )
}

export function AppShell({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  const { meta, close } = useHousehold()
  const size = useSizeClass()
  const wide = isWide(size)
  const count = toDoCount(close)
  const current = sectionOf(pathname)
  const slow = useSlowActivity()

  return (
    <div className="min-h-screen bg-page text-ink">
      <a
        href="#content"
        onClick={(e) => {
          // Move focus without touching the address: the demo's router keeps the page after a #.
          e.preventDefault()
          document.getElementById('content')?.focus()
        }}
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-surface focus:px-3 focus:py-2 focus:shadow-float"
      >
        Skip to content
      </a>
      <ActivityBar />
      {isDemo() && <DemoBanner />}
      {wide && (
        <div className="mx-auto flex max-w-page items-center gap-4 px-6 pt-4 large:px-8">
          <RouterLink href="/" className="shrink-0 rounded-control focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent">
            <Logo variant="lockup" title="Njord, overview" className="h-7" />
          </RouterLink>
          <MainNav
            link={RouterLink}
            current={current}
            items={[
              { label: 'Overview', href: '/' },
              { label: 'Inbox', href: '/inbox', count },
              { label: 'Accounts', href: '/accounts' },
              { label: 'Markets', href: '/markets' },
              { label: 'Transactions', href: '/transactions' },
              { label: 'Cash plan', href: '/cash-plan' },
              { label: 'Plan', href: '/plan' },
            ]}
          />
          <div className="ml-auto flex items-center gap-2">
            {usesPerson(pathname) && <PersonSwitchConnected variant="segmented" />}
            <RouterLink
              href="/settings"
              aria-label="Settings"
              aria-current={current === '/settings' ? 'page' : undefined}
              className="grid size-10 place-items-center rounded-full bg-surface text-ink shadow-tile hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent [&>svg]:size-5"
            >
              <GearIcon />
            </RouterLink>
          </div>
        </div>
      )}
      {meta?.is_demo && !isDemo() && (
        <div className="mx-auto max-w-page px-4 pt-3 medium:px-6 large:px-8">
          <p className="rounded-control bg-surface-2 px-4 py-2 text-sm text-ink">
            You are looking at the demo household.{' '}
            <RouterLink href="/settings/data" className="font-semibold text-accent underline-offset-2 hover:underline">
              Remove it
            </RouterLink>
          </p>
        </div>
      )}
      <main id="content" tabIndex={-1} aria-busy={slow} className="mx-auto max-w-page px-4 pt-2 pb-28 outline-none medium:px-6 expanded:pt-6 expanded:pb-12 large:px-8">
        {children}
      </main>
      {!wide && (
        <div className="fixed inset-x-0 bottom-0 z-30">
          <TabBar
            link={RouterLink}
            current={current}
            items={[
              { label: 'Overview', href: '/', icon: <HomeIcon /> },
              { label: 'Inbox', href: '/inbox', icon: <InboxIcon />, count },
              { label: 'Accounts', href: '/accounts', icon: <AccountsIcon /> },
              { label: 'Transactions', href: '/transactions', icon: <TransactionsIcon /> },
              { label: 'More', href: '/more', icon: <MoreIcon /> },
            ]}
          />
        </div>
      )}
    </div>
  )
}
