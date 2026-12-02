import clsx from 'clsx'
import { bpToPercent } from '../../lib/shares'
import { indexOf, initial, memberBg, type Person } from './people'

export interface OwnerShare {
  member_id: number
  member_name: string
  share_bp: number
}

// Who owns an account: coloured initials, and a 40px bar split by their shares.
export function OwnerDots({ owners, members, bar = true, className }: { owners: readonly OwnerShare[]; members: readonly Person[]; bar?: boolean; className?: string }) {
  const sorted = [...owners].sort((a, b) => indexOf(members, a.member_id) - indexOf(members, b.member_id))
  const words = sorted.map((o) => `${o.member_name} ${bpToPercent(o.share_bp)}%`).join(', ')
  return (
    <span role="img" aria-label={words} className={clsx('inline-flex items-center gap-1.5', className)}>
      <span className="flex -space-x-1">
        {sorted.map((o) => (
          <span key={o.member_id} className={clsx('grid size-5 place-items-center rounded-full text-[10px] font-bold text-page ring-2 ring-surface', memberBg(indexOf(members, o.member_id)))}>
            {initial(o.member_name)}
          </span>
        ))}
      </span>
      {bar && sorted.length > 1 && (
        <span aria-hidden="true" className="flex h-1.5 w-10 overflow-hidden rounded-full">
          {sorted.map((o) => (
            <span key={o.member_id} className={memberBg(indexOf(members, o.member_id))} style={{ width: `${o.share_bp / 100}%` }} />
          ))}
        </span>
      )}
    </span>
  )
}
