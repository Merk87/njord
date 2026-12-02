import clsx from 'clsx'

// Njord's mark: one income splitting into housing, everyday and saved, drawn like the flow chart
// (solid nodes, translucent links). Colours come from the theme, so it follows light and dark.
// `tone="mono"` draws it in the current text colour. Files for other uses: docs/design/logo/.
const LINKS = ["M21 20.00C32.0 20.00 32.0 8.00 43 8.00L43 22.06C32.0 22.06 32.0 28.88 21 28.88Z", "M21 28.88C32.0 28.88 32.0 27.06 43 27.06L43 35.80C32.0 35.80 32.0 34.40 21 34.40Z", "M21 34.40C32.0 34.40 32.0 40.80 43 40.80L43 56.00C32.0 56.00 32.0 44.00 21 44.00Z"] as const
const BLOCKS = [[8, 14.06], [27.06, 8.74], [40.8, 15.2]] as const
const FILLS = ['fill-flow-housing', 'fill-flow-everyday', 'fill-flow-saved'] as const
// "Njord" in Instrument Sans at 80% width, weight 600, outlined so it never depends on a font.
const WORD = 'M58 0V-720H202L414 -105L385 -101V-720H497V0H353L141 -615L170 -619V0Z M551.0 215Q533.0 215 521.0 213.5Q509.0 212 498.0 208V118Q504.0 119 512.0 120.5Q520.0 122 529.0 122Q550.0 122 562.0 112.5Q574.0 103 574.0 82V-510H691.0V89Q691.0 148 656.0 181.5Q621.0 215 551.0 215ZM569.0 -593V-723H696.0V-593Z M946.0 10Q882.0 10 833.5 -23.5Q785.0 -57 759.0 -117.5Q733.0 -178 733.0 -257Q733.0 -336 759.5 -395.0Q786.0 -454 833.5 -487.0Q881.0 -520 946.0 -520Q1012.0 -520 1059.5 -487.0Q1107.0 -454 1133.5 -395.0Q1160.0 -336 1160.0 -257Q1160.0 -178 1134.0 -117.5Q1108.0 -57 1060.0 -23.5Q1012.0 10 946.0 10ZM946.0 -84Q975.0 -84 995.5 -103.0Q1016.0 -122 1027.5 -160.5Q1039.0 -199 1039.0 -257Q1039.0 -344 1014.0 -385.0Q989.0 -426 946.0 -426Q904.0 -426 879.0 -384.5Q854.0 -343 854.0 -257Q854.0 -199 865.5 -160.5Q877.0 -122 897.5 -103.0Q918.0 -84 946.0 -84Z M1205.0 0V-510H1317.0V-390H1322.0V0ZM1322.0 -296 1306.0 -388Q1323.0 -457 1354.5 -488.5Q1386.0 -520 1431.0 -520Q1444.0 -520 1453.0 -517V-402Q1450.0 -403 1443.5 -403.5Q1437.0 -404 1427.0 -404Q1377.0 -404 1349.5 -378.0Q1322.0 -352 1322.0 -296Z M1754.0 0V-103L1762.0 -100Q1751.0 -47 1712.5 -18.5Q1674.0 10 1622.0 10Q1569.0 10 1530.5 -21.5Q1492.0 -53 1471.5 -110.5Q1451.0 -168 1451.0 -249Q1451.0 -333 1473.0 -393.5Q1495.0 -454 1534.5 -487.0Q1574.0 -520 1628.0 -520Q1678.0 -520 1716.5 -490.0Q1755.0 -460 1763.0 -404L1749.0 -402V-720H1866.0V0ZM1663.0 -86Q1707.0 -86 1730.5 -128.5Q1754.0 -171 1754.0 -256Q1754.0 -342 1730.0 -383.0Q1706.0 -424 1663.0 -424Q1620.0 -424 1596.0 -381.5Q1572.0 -339 1572.0 -254Q1572.0 -169 1596.0 -127.5Q1620.0 -86 1663.0 -86Z'

function Mark({ mono, linkOpacity = mono ? 0.4 : 0.38 }: { mono: boolean; linkOpacity?: number }) {
  return (
    <>
      <rect x="12" y="20" width="9" height="24" rx="2" className={mono ? 'fill-current' : 'fill-flow-source'} />
      {LINKS.map((d, i) => (
        <path key={d} d={d} className={mono ? 'fill-current' : FILLS[i]} fillOpacity={linkOpacity} />
      ))}
      {BLOCKS.map(([y, h], i) => (
        <rect key={y} x="43" y={y} width="9" height={h} rx="2" className={mono ? 'fill-current' : FILLS[i]} />
      ))}
    </>
  )
}

export function Logo({
  variant = 'lockup',
  tone = 'colour',
  className,
  title = 'Njord',
}: {
  variant?: 'lockup' | 'symbol' | 'icon'
  tone?: 'colour' | 'mono'
  className?: string
  title?: string
}) {
  const mono = tone === 'mono'
  if (variant === 'icon') {
    return (
      <svg viewBox="0 0 64 64" role="img" aria-label={title} className={clsx('h-8 w-8', className)}>
        <rect width="64" height="64" rx="14" className="fill-accent" />
        <g className="text-page">
          <Mark mono linkOpacity={0.55} />
        </g>
      </svg>
    )
  }
  if (variant === 'symbol') {
    return (
      <svg viewBox="12 8 40 48" role="img" aria-label={title} className={clsx('h-8 w-auto text-ink', className)}>
        <Mark mono={mono} />
      </svg>
    )
  }
  return (
    <svg viewBox="0 -800 2892 1060" role="img" aria-label={title} className={clsx('h-8 w-auto text-ink', className)}>
      <g transform="translate(-216.0 -936.0) scale(18.0000)">
        <Mark mono={mono} />
      </g>
      <path transform="translate(972.0 0)" d={WORD} className="fill-current" />
    </svg>
  )
}
