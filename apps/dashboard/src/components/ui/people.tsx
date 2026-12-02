import clsx from 'clsx'

export interface Person {
  id: number
  name: string
}

// People are colours by their position in the household (creation order), never by name.
// Written out in full so Tailwind sees every class.
const BG = ['bg-member-1', 'bg-member-2', 'bg-member-3', 'bg-member-4', 'bg-member-5', 'bg-member-6', 'bg-member-7', 'bg-member-8'] as const
const TEXT = ['text-member-1', 'text-member-2', 'text-member-3', 'text-member-4', 'text-member-5', 'text-member-6', 'text-member-7', 'text-member-8'] as const

export const memberBg = (index: number) => BG[((index % BG.length) + BG.length) % BG.length]
export const memberText = (index: number) => TEXT[((index % TEXT.length) + TEXT.length) % TEXT.length]
export const indexOf = (people: readonly Person[], id: number) => {
  const sorted = [...people].sort((a, b) => a.id - b.id)
  return Math.max(0, sorted.findIndex((p) => p.id === id))
}
export const initial = (name: string) => (name.trim()[0] ?? '?').toUpperCase()

// A person's initial in their colour, so colour is never the only cue.
export function PersonMark({ people, id, name, size = 'sm', className }: { people: readonly Person[]; id: number; name: string; size?: 'sm' | 'md'; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={clsx(
        'inline-grid shrink-0 place-items-center font-bold text-page',
        size === 'sm' ? 'size-5 rounded-full text-[11px]' : 'size-9 rounded-control text-sm',
        memberBg(indexOf(people, id)),
        className,
      )}
    >
      {initial(name)}
    </span>
  )
}
