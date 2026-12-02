import clsx from 'clsx'
import type { ReactNode } from 'react'
import { PersonSwitch } from '../ui'
import { useHousehold } from '../../lib/household'
import { isWide, usePersonView, useSizeClass } from '../../lib/useUrlState'
import { BackIcon } from './icons'
import { RouterLink } from './RouterLink'

// The person switch, wired to `?view=`. Hidden when the household has one person.
export function PersonSwitchConnected({ variant }: { variant: 'segmented' | 'chip' }) {
  const { members } = useHousehold()
  const [view, setView] = usePersonView()
  if (members.length < 2) return null
  return <PersonSwitch members={members} value={view} onChange={setView} variant={variant} />
}

// Every page opens with its title, the sentence that says what it answers, and its actions.
// Compact screens: a 56px header row (title left, actions right), the person chip underneath.
export function PageHeader({
  title,
  sentence,
  actions,
  person,
  back,
  className,
  children,
}: {
  title: ReactNode
  sentence?: ReactNode
  actions?: ReactNode
  person?: boolean
  back?: { label: string; href: string }
  className?: string
  children?: ReactNode
}) {
  const wide = isWide(useSizeClass())
  return (
    <header className={clsx('mb-5 expanded:mb-6', className)}>
      {back && (
        <RouterLink href={back.href} className="mb-1 -ml-1 inline-flex min-h-11 items-center gap-1 rounded-control px-1 text-sm text-accent hover:underline focus-visible:outline-2 focus-visible:outline-accent medium:min-h-0">
          <span className="size-4 [&>svg]:size-4"><BackIcon /></span>
          {back.label}
        </RouterLink>
      )}
      <div className="flex min-h-14 flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h1 className="text-title font-semibold text-ink expanded:text-[1.75rem]">{title}</h1>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {person && !wide && (
        <div className="mt-1">
          <PersonSwitchConnected variant="chip" />
        </div>
      )}
      {sentence && <p className="mt-1 max-w-3xl text-sm text-muted">{sentence}</p>}
      {children}
    </header>
  )
}
