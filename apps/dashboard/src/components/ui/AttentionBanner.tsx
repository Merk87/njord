import clsx from 'clsx'
import { useState } from 'react'
import type { LinkComponent } from './nav'

const A: LinkComponent = ({ href, ...rest }) => <a href={href} {...rest} />
const KEY = 'njord-attention-dismissed'

const sentence = (items: readonly string[]) => {
  const joined = items.length <= 1 ? items.join('') : `${items.slice(0, -1).join(', ')}, and ${items[items.length - 1]}`
  return joined ? `${joined[0].toUpperCase()}${joined.slice(1)}.` : ''
}

// One line about what needs the person, with the action that fixes it. Dismissed for the session,
// until the list changes.
export function AttentionBanner({
  items,
  action,
  link: Link = A,
  compact,
  className,
}: {
  items: readonly string[]
  action: { label: string; href: string }
  link?: LinkComponent
  compact?: boolean
  className?: string
}) {
  const signature = items.join('|')
  const [dismissed, setDismissed] = useState(() => {
    try {
      return sessionStorage.getItem(KEY) === signature
    } catch {
      return false
    }
  })
  if (items.length === 0 || dismissed) return null
  const count = `${items.length} ${items.length === 1 ? 'thing needs' : 'things need'} you.`
  return (
    <section aria-label="Things that need you" className={clsx('flex items-center gap-3 rounded-control bg-warn/10 px-4 py-2.5 text-sm', className)}>
      <p className="min-w-0 flex-1 text-ink">
        <strong className="font-semibold text-warn">{count}</strong>
        {!compact && <span className="ml-2">{sentence(items)}</span>}
      </p>
      <Link href={action.href} className="shrink-0 font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
        {compact ? 'See' : action.label}
      </Link>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={() => {
          try {
            sessionStorage.setItem(KEY, signature)
          } catch {
            // nothing to remember it in
          }
          setDismissed(true)
        }}
        className="grid size-8 shrink-0 place-items-center rounded-full text-muted hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent"
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <path d="m4 4 8 8M12 4l-8 8" />
        </svg>
      </button>
    </section>
  )
}
