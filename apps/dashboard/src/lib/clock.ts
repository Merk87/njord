// "Today" for the whole dashboard. The demo build freezes it at the day the demo was recorded
// (VITE_DEMO_TODAY, YYYY-MM-DD), so the dates pages put in their requests match what was saved.
export function now(): Date {
  const demo = import.meta.env.VITE_DEMO_TODAY
  if (typeof demo === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(demo)) {
    const [y, m, d] = demo.split('-').map(Number)
    return new Date(y, m - 1, d, 12)
  }
  return new Date()
}
