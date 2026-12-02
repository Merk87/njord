import clsx from 'clsx'
import { useId, useState } from 'react'

// Ask a question in plain words, or search. Compact screens hide the suggestions.
export function AskBar({
  placeholder = 'Ask anything',
  suggestions = [],
  onAsk,
  className,
}: {
  placeholder?: string
  suggestions?: readonly string[]
  onAsk: (question: string) => void
  className?: string
}) {
  const id = useId()
  const [q, setQ] = useState('')
  const ask = (text: string) => {
    const t = text.trim()
    if (t) onAsk(t)
  }
  return (
    <form
      role="search"
      onSubmit={(e) => {
        e.preventDefault()
        ask(q)
      }}
      className={clsx(
        'flex items-center gap-3 rounded-full bg-surface px-4 py-2.5 shadow-tile ring-2 ring-accent/15 medium:rounded-tile medium:px-5 medium:py-3.5',
        className,
      )}
    >
      <svg aria-hidden="true" viewBox="0 0 20 20" className="size-5 shrink-0 text-accent" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <circle cx="9" cy="9" r="6" />
        <path d="m13.5 13.5 4 4" />
      </svg>
      <label htmlFor={id} className="sr-only">Ask a question</label>
      <input
        id={id}
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={placeholder}
        className="min-w-0 flex-1 bg-transparent text-base text-ink placeholder:text-muted focus:outline-none medium:text-question"
      />
      {suggestions.length > 0 && (
        <ul className="hidden gap-2 expanded:flex">
          {suggestions.slice(0, 3).map((s) => (
            <li key={s}>
              <button
                type="button"
                onClick={() => {
                  setQ(s)
                  ask(s)
                }}
                className="rounded-full border border-line bg-surface-2 px-3 py-1 text-sm whitespace-nowrap text-ink hover:border-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                {s}
              </button>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}
