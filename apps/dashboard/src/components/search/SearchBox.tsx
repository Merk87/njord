import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import { AskBar } from '../ui'
import { RouterLink } from '../shell/RouterLink'

interface Hit {
  id: string | number
  label: string
  detail?: string
}
export interface SearchResult {
  accounts: Hit[]
  payees: Hit[]
  categories: Hit[]
  pages: Hit[]
}

// Where each kind of result goes.
const hrefOf = {
  accounts: (h: Hit) => `/accounts/${h.id}`,
  payees: (h: Hit) => `/transactions?q=${encodeURIComponent(String(h.id))}`,
  categories: (h: Hit) => `/transactions?category=${encodeURIComponent(String(h.id))}`,
  pages: (h: Hit) => String(h.id),
}
const GROUPS = [
  ['accounts', 'Accounts'],
  ['payees', 'Payees'],
  ['categories', 'Categories'],
  ['pages', 'Pages'],
] as const

// The AskBar wired to GET /search: plain matching over accounts, payees,
// categories and pages, each result a link. A shortcut (such as "Close November") goes straight there.
export function SearchBox({
  placeholder,
  suggestions = [],
  shortcuts = {},
  className,
}: {
  placeholder: string
  suggestions?: string[]
  shortcuts?: Record<string, string>
  className?: string
}) {
  const navigate = useNavigate()
  const [asked, setAsked] = useState<string | null>(null)
  const [result, setResult] = useState<SearchResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function ask(q: string) {
    const shortcut = shortcuts[q.toLowerCase()]
    if (shortcut) {
      navigate(shortcut)
      return
    }
    setAsked(q)
    setError(null)
    try {
      setResult(await api.get<SearchResult>(`/search?q=${encodeURIComponent(q.slice(0, 100))}`))
    } catch (e) {
      setResult(null)
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    }
  }

  const total = result ? GROUPS.reduce((n, [k]) => n + (result[k]?.length ?? 0), 0) : 0
  return (
    <div className={className}>
      <AskBar placeholder={placeholder} suggestions={suggestions} onAsk={(q) => void ask(q)} />
      {asked !== null && (result || error) && (
        <section aria-label={`Results for ${asked}`} className="mt-2 rounded-tile bg-surface p-4 shadow-float" onKeyDown={(e) => e.key === 'Escape' && setAsked(null)}>
          <div className="mb-2 flex items-center justify-between">
            <p role="status" className="text-sm text-muted">
              {error ? error : total === 0 ? `Nothing matches “${asked}”.` : `${total} ${total === 1 ? 'match' : 'matches'} for “${asked}”`}
            </p>
            <button type="button" onClick={() => setAsked(null)} className="text-sm font-semibold text-accent hover:underline">
              Close
            </button>
          </div>
          {result && total > 0 && (
            <div className="grid gap-4 medium:grid-cols-2 expanded:grid-cols-4">
              {GROUPS.filter(([k]) => (result[k]?.length ?? 0) > 0).map(([k, title]) => (
                <div key={k}>
                  <h2 className="mb-1 text-label font-semibold text-muted">{title}</h2>
                  <ul>
                    {result[k].map((h) => (
                      <li key={`${k}-${h.id}`}>
                        <RouterLink href={hrefOf[k](h)} className="block rounded-control px-2 py-1.5 text-sm text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent">
                          {h.label}
                          {h.detail && <span className="ml-1 text-[13px] text-muted">{h.detail}</span>}
                        </RouterLink>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
