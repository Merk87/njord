import clsx from 'clsx'
import type { ReactNode } from 'react'
import type { LinkComponent } from './nav'

const A: LinkComponent = ({ href, ...rest }) => <a href={href} {...rest} />

// The standard list row: a marker, a title and a secondary line, the amount at the end. When it
// goes somewhere the whole row is the link.
export function MoneyRow({
  title,
  secondary,
  marker,
  amount,
  amountClassName,
  after,
  trailing,
  href,
  onClick,
  chevron,
  link: Link = A,
  className,
  ...rest
}: {
  title: ReactNode
  secondary?: ReactNode
  marker?: ReactNode
  amount?: ReactNode
  amountClassName?: string
  after?: ReactNode // under the amount, e.g. a change
  trailing?: ReactNode // between the text and the amount, e.g. a sparkline
  href?: string
  onClick?: () => void
  chevron?: boolean
  link?: LinkComponent
  className?: string
  onMouseEnter?: () => void
  onMouseLeave?: () => void
  onFocus?: () => void
  onBlur?: () => void
}) {
  const body = (
    <>
      {marker && <span className="flex shrink-0 items-center">{marker}</span>}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm text-ink">{title}</span>
        {secondary && <span className="block text-[13px] text-muted">{secondary}</span>}
      </span>
      {trailing}
      {(amount !== undefined || after) && (
        <span className="shrink-0 text-right">
          {amount !== undefined && <span className={clsx('figure block text-sm text-ink', amountClassName)}>{amount}</span>}
          {after && <span className="block text-[13px]">{after}</span>}
        </span>
      )}
      {chevron && (
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="m6 3.5 4.5 4.5L6 12.5" />
        </svg>
      )}
    </>
  )
  const style = clsx(
    'flex min-h-12 w-full items-center gap-3 py-2 text-left',
    (href || onClick) && 'rounded-control -mx-2 px-2 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent',
    className,
  )
  if (href) {
    return (
      <Link href={href} className={style} {...rest}>
        {body}
      </Link>
    )
  }
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={style} {...rest}>
        {body}
      </button>
    )
  }
  return (
    <div className={style} {...rest}>
      {body}
    </div>
  )
}
