import clsx from 'clsx'
import type { ComponentType, ReactNode } from 'react'

// Links are plain <a> by default; the app passes its router's link so navigation stays client-side.
export type LinkProps = {
  href: string
  className?: string
  children: ReactNode
  'aria-current'?: 'page' | 'step'
  'aria-label'?: string
  onClick?: () => void
  onMouseEnter?: () => void
  onMouseLeave?: () => void
  onFocus?: () => void
  onBlur?: () => void
}
export type LinkComponent = ComponentType<LinkProps>
const A: LinkComponent = ({ href, ...rest }) => <a href={href} {...rest} />

export interface NavItem {
  label: string
  href: string
  count?: number
}

// Main navigation from medium screens up: one pill with the most used pages and "N more".
export function MainNav({
  items,
  current,
  more,
  link: Link = A,
}: {
  items: readonly NavItem[]
  current: string
  more?: { href: string; count: number }
  link?: LinkComponent
}) {
  const pill = 'inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-sm whitespace-nowrap transition-colors duration-150 ease-corriente focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'
  return (
    <nav aria-label="Main" className="inline-flex max-w-full gap-0.5 overflow-x-auto rounded-full bg-surface p-1 shadow-tile">
      {items.map((item) => {
        const on = item.href === current
        return (
          <Link key={item.href} href={item.href} aria-current={on ? 'page' : undefined} className={clsx(pill, on ? 'bg-ink font-semibold text-page' : 'text-ink hover:bg-surface-2')}>
            {item.label}
            {item.count ? (
              <>
                <span aria-hidden="true" className={clsx('font-bold', on ? 'text-page' : 'text-accent')}>{item.count}</span>
                <span className="sr-only">, {item.count} new</span>
              </>
            ) : null}
          </Link>
        )
      })}
      {more && (
        <Link href={more.href} aria-current={more.href === current ? 'page' : undefined} className={clsx(pill, more.href === current ? 'bg-ink font-semibold text-page' : 'text-muted hover:bg-surface-2')}>
          {more.count} more
        </Link>
      )}
    </nav>
  )
}

export interface TabItem extends NavItem {
  icon: ReactNode
}

// Main navigation on compact screens: five destinations at the bottom of the screen.
export function TabBar({ items, current, link: Link = A }: { items: readonly TabItem[]; current: string; link?: LinkComponent }) {
  return (
    <nav aria-label="Main" className="border-t border-line bg-surface pb-[env(safe-area-inset-bottom)]">
      <ul className="grid" style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}>
        {items.map((item) => {
          const on = item.href === current
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={on ? 'page' : undefined}
                className={clsx(
                  'flex min-h-12 flex-col items-center justify-center gap-0.5 py-1.5 text-[11px] leading-tight focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent',
                  on ? 'font-semibold text-ink' : 'text-muted',
                )}
              >
                <span className={clsx('relative flex h-7 w-12 items-center justify-center rounded-full [&>svg]:size-5', on && 'bg-surface-2')}>
                  {item.icon}
                  {item.count ? (
                    <span aria-hidden="true" className="absolute -top-0.5 right-1.5 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] font-bold leading-4 text-page">
                      {item.count}
                    </span>
                  ) : null}
                </span>
                {item.label}
                {item.count ? <span className="sr-only">, {item.count} new</span> : null}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
