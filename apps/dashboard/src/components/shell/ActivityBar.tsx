import { useSyncExternalStore } from 'react'
import { activity } from '../../api/client'

// True while a request has been out long enough to say so (importing, saving, a slow page).
export const useSlowActivity = () => useSyncExternalStore(activity.subscribe, activity.slow, () => false)

// A thin line along the top of the window while Njord is working. Quick requests never show it.
// With reduced motion it is a still, full-width line.
export function ActivityBar() {
  const slow = useSlowActivity()
  if (!slow) return null
  return (
    <div role="progressbar" aria-label="Working…" className="pointer-events-none fixed inset-x-0 top-0 z-50 h-1 overflow-hidden bg-accent/20">
      <div className="h-full w-1/3 bg-accent motion-safe:animate-working motion-reduce:w-full" />
    </div>
  )
}
