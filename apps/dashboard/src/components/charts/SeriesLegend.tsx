export interface LegendItem {
  label: string
  colour: string
  dashed?: boolean
  area?: boolean // a shaded band rather than a line
  solid?: boolean // an area legend entry for a bar: the full series colour, not a wash
  tick?: boolean // a short upright mark, like the ticks under a chart's axis
}

// A plain HTML legend: the same words and colours as the chart, readable by screen readers.
export default function SeriesLegend({ items }: { items: LegendItem[] }) {
  return (
    <ul aria-label="Legend" className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-label text-muted">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          {i.tick ? (
            <span aria-hidden className="inline-block h-3 w-px" style={{ background: i.colour }} />
          ) : i.area ? (
            <span aria-hidden className="inline-block size-2.5 rounded-sm" style={{ background: i.colour, opacity: i.solid ? 1 : 0.5 }} />
          ) : (
            <span
              aria-hidden
              className="inline-block w-5"
              style={{ borderTop: `2px ${i.dashed ? 'dashed' : 'solid'} ${i.colour}` }}
            />
          )}
          {i.label}
        </li>
      ))}
    </ul>
  )
}
