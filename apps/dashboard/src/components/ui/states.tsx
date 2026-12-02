import clsx from 'clsx'
import type { ReactNode } from 'react'
import { isDemo, NOT_IN_DEMO } from '../../demo/mode'
import type { LinkComponent } from './nav'

// The states every tile handles: loading, empty and error. Loading keeps the tile's
// title and draws blocks the size of what is coming; the tile around it sets aria-busy.

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={clsx('rounded-control bg-surface-2 motion-safe:animate-pulse', className)} />
}

export function SkeletonRows({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div aria-hidden="true" className={clsx('space-y-3', className)}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-3">
          <Skeleton className="h-4 flex-1" />
          <Skeleton className="h-4 w-16" />
        </div>
      ))}
    </div>
  )
}

const A: LinkComponent = ({ href, ...rest }) => <a href={href} {...rest} />
type Action = { label: string; onClick: () => void; href?: undefined } | { label: string; href: string; onClick?: undefined }

const actionStyle =
  'inline-flex items-center justify-center rounded-control border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

// Why it is empty, and the one thing that fixes it.
export function EmptyState({ children, action, link: Link = A, className }: { children: ReactNode; action?: Action; link?: LinkComponent; className?: string }) {
  return (
    <div className={clsx('flex flex-col items-start gap-3 py-2', className)}>
      <p className="text-sm text-muted">{children}</p>
      {action &&
        (action.href !== undefined ? (
          <Link href={action.href} className={actionStyle}>
            {action.label}
          </Link>
        ) : (
          <button type="button" onClick={action.onClick} className={actionStyle}>
            {action.label}
          </button>
        ))}
    </div>
  )
}

// One failed tile never blanks the page: it says so and offers to fetch again.
export function ErrorState({ onRetry, message, className }: { onRetry: () => void; message?: string; className?: string }) {
  return (
    <div role="alert" className={clsx('flex flex-wrap items-center gap-3 py-2', className)}>
      {isDemo() ? (
        // In the demo a tile fails only when its answer was never recorded: say so plainly.
        <p className="text-sm text-ink">{NOT_IN_DEMO}</p>
      ) : (
        <>
          <p className="text-sm text-ink">Could not load this.</p>
          {message && <p className="sr-only">{message}</p>}
        </>
      )}
      <button type="button" onClick={onRetry} className={actionStyle}>
        Try again
      </button>
    </div>
  )
}
