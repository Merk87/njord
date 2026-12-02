// Tiny inline trend line. Pixel geometry only; the values come from the backend.
export default function Sparkline({ values, width = 84, height = 24 }: { values: (number | null)[]; width?: number; height?: number }) {
  const points = values.flatMap((v, i) => (v === null ? [] : [{ i, v }]))
  let line: string | null = null
  if (points.length >= 2) {
    const min = Math.min(...points.map((p) => p.v))
    const max = Math.max(...points.map((p) => p.v))
    const span = max - min
    const last = values.length - 1 || 1
    line = points
      .map(({ i, v }) => {
        const x = (i / last) * (width - 2) + 1
        const y = span === 0 ? height / 2 : height - 2 - ((v - min) / span) * (height - 4)
        return `${x.toFixed(1)},${y.toFixed(1)}`
      })
      .join(' ')
  }
  return (
    <svg role="img" aria-label="Balance trend" width={width} height={height} className="text-muted">
      {line && <polyline points={line} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" />}
    </svg>
  )
}
