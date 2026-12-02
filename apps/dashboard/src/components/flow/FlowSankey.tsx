import clsx from 'clsx'
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Sankey } from 'recharts'
import { flowChart as F, motion } from '../../design-tokens'
import { usePalette } from '../../theme'
import type { FlowLink, FlowNode } from '../../types'

// Draws one level of the money flow. Figures come from the server; this only lays them out.
// Links take the colour of the group they feed. The chart is one tab stop (role="group"); inside
// it the nodes take a roving focus: Up and Down move within a column, Left and Right move to the
// largest connected node in the next column, Enter or Space follow, Escape goes up a level.
// Pointing at or focusing a node or band lights it and what it touches and shows a tooltip.

export interface FlowTip {
  title: string
  amount: string
  lines: string[]
  action?: string
}

export type FlowTarget = { kind: 'node'; node: FlowNode } | { kind: 'link'; link: FlowLink; source: FlowNode; target: FlowNode }

const LABEL_CHARS = 26
const clip = (text: string) => (text.length > LABEL_CHARS ? `${text.slice(0, LABEL_CHARS - 1)}…` : text)

// The width of the box the chart sits in, followed as it resizes. Falls back to a fixed width
// where the browser cannot measure (tests).
export function useMeasuredWidth(fallback: number) {
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  const [width, setWidth] = useState(fallback)
  useEffect(() => {
    if (!box || typeof ResizeObserver === 'undefined') return
    const first = Math.round(box.getBoundingClientRect().width)
    if (first > 0) setWidth(Math.max(280, first))
    const observer = new ResizeObserver(([entry]) => {
      const measured = Math.round(entry.contentRect.width)
      if (measured > 0) setWidth(Math.max(280, measured))
    })
    observer.observe(box)
    return () => observer.disconnect()
  }, [box])
  return [width, setBox] as const
}

export function FlowSankey({
  nodes,
  links,
  label,
  height = F.height,
  minWidth = 0,
  rightRoom = F.labelRoom,
  small,
  onSelect,
  selectable = () => true,
  highlight = null,
  onHover,
  describe,
  valueText,
  sideText,
  onEscape,
  faded,
  focusKey,
  className,
}: {
  nodes: readonly FlowNode[]
  links: readonly FlowLink[]
  label: string
  height?: number
  minWidth?: number
  rightRoom?: number
  small?: boolean
  onSelect: (nodeId: string) => void
  selectable?: (node: FlowNode) => boolean
  highlight?: string | null
  onHover?: (nodeId: string | null) => void
  describe: (target: FlowTarget) => FlowTip
  valueText: (node: FlowNode) => string
  sideText?: (node: FlowNode) => { text: string; tone: 'ok' | 'danger' | 'muted' } | null
  onEscape?: () => void
  faded?: boolean
  focusKey?: string // when it changes, focus moves into the chart (after a navigation)
  className?: string
}) {
  const p = usePalette()
  const [measured, box] = useMeasuredWidth(960)
  const width = Math.max(measured, minWidth)
  const wrap = useRef<HTMLDivElement | null>(null)
  const refs = useRef(new Map<string, SVGGElement>())
  const places = useRef(new Map<string, { x: number; y: number; w: number; h: number }>())
  const [focusId, setFocusId] = useState<string | null>(null)
  const [hover, setHover] = useState<{ kind: 'node' | 'link'; index: number } | null>(null)
  const [tip, setTip] = useState<{ x: number; y: number; tip: FlowTip } | null>(null)

  const index = new Map(nodes.map((n, i) => [n.id, i]))
  const data = {
    nodes: nodes.map((n) => ({ id: n.id, name: n.label, group: n.group, column: n.column, node: n })),
    links: links
      .filter((l) => index.has(l.source) && index.has(l.target) && l.value_minor > 0)
      .map((l) => ({ source: index.get(l.source) ?? 0, target: index.get(l.target) ?? 0, value: l.value_minor, link: l })),
  }
  const colour = (g: string | null) => (g === 'housing' ? p.flowHousing : g === 'everyday' ? p.flowEveryday : g === 'saved' ? p.flowSaved : p.flowSource)

  // The diagram is replaced when the level changes: forget what was under the pointer.
  const signature = nodes.map((n) => n.id).join('|')
  useEffect(() => {
    setHover(null)
    setTip(null)
    setFocusId((f) => (f && index.has(f) ? f : null))
    // only when the set of nodes changes
  }, [signature])

  const externally = highlight !== null && index.has(highlight) ? index.get(highlight)! : null
  const lit = (() => {
    const active = hover && (hover.kind === 'link' ? data.links[hover.index] : hover.index < nodes.length) ? hover : externally !== null ? { kind: 'node' as const, index: externally } : null
    if (!active) return null
    const ls = new Set<number>()
    const ns = new Set<number>()
    if (active.kind === 'link') ls.add(active.index)
    else {
      ns.add(active.index)
      data.links.forEach((l, i) => (l.source === active.index || l.target === active.index) && ls.add(i))
    }
    ls.forEach((i) => {
      ns.add(data.links[i].source)
      ns.add(data.links[i].target)
    })
    return { links: ls, nodes: ns, strong: hover === null && externally !== null }
  })()
  const muted = lit?.strong ? 0.1 : F.linkOpacityMuted
  const linkOpacity = (i: number) => (!lit ? F.linkOpacity : lit.links.has(i) ? F.linkOpacityActive : muted)
  const nodeOpacity = (i: number) => (!lit || lit.nodes.has(i) ? 1 : lit.strong ? 0.25 : 0.35)

  const showTip = (target: FlowTarget, x: number, y: number) => setTip({ x, y, tip: describe(target) })
  const at = (e: { clientX: number; clientY: number }) => {
    const r = wrap.current?.getBoundingClientRect()
    return r ? { x: e.clientX - r.left, y: e.clientY - r.top } : { x: 0, y: 0 }
  }

  // Keyboard: neighbours by drawn position.
  function move(from: FlowNode, key: string): FlowNode | null {
    const here = places.current.get(from.id)
    if (key === 'ArrowUp' || key === 'ArrowDown') {
      const same = nodes.filter((n) => n.column === from.column && n.id !== from.id && places.current.has(n.id))
      const y = here?.y ?? 0
      const candidates = same.filter((n) => (key === 'ArrowUp' ? places.current.get(n.id)!.y < y : places.current.get(n.id)!.y > y))
      candidates.sort((a, b) => Math.abs(places.current.get(a.id)!.y - y) - Math.abs(places.current.get(b.id)!.y - y))
      return candidates[0] ?? null
    }
    const right = key === 'ArrowRight'
    const touching = links
      .filter((l) => (right ? l.source === from.id : l.target === from.id))
      .map((l) => ({ node: nodes.find((n) => n.id === (right ? l.target : l.source)), value: l.value_minor }))
      .filter((c): c is { node: FlowNode; value: number } => !!c.node)
      .sort((a, b) => b.value - a.value)
    return touching[0]?.node ?? null
  }

  function onKeyDown(e: KeyboardEvent, n: FlowNode) {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (selectable(n)) onSelect(n.id)
      return
    }
    if (e.key === 'Escape' && onEscape) {
      e.preventDefault()
      onEscape()
      return
    }
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) return
    e.preventDefault()
    const next = move(n, e.key)
    if (next) {
      setFocusId(next.id)
      refs.current.get(next.id)?.focus()
    }
  }

  const first = focusId && index.has(focusId) ? focusId : (nodes[0]?.id ?? null)

  // After a navigation the new level's chart takes focus, so keyboard users carry on from there.
  const lastKey = useRef(focusKey)
  const pending = useRef(false)
  useEffect(() => {
    if (focusKey !== lastKey.current) {
      lastKey.current = focusKey
      pending.current = true
    }
  }, [focusKey])
  useEffect(() => {
    if (!pending.current || !first || faded) return
    const el = refs.current.get(first)
    if (el) {
      pending.current = false
      el.focus()
    }
  })
  const textHalo = { paintOrder: 'stroke' as const, stroke: p.surface, strokeWidth: 3, strokeLinejoin: 'round' as const }
  const fontSize = small ? 11 : F.labelSize

  return (
    <div
      ref={(el) => {
        wrap.current = el
        box(el)
      }}
      className={clsx('relative', faded && 'opacity-60 transition-opacity', className)}
      onMouseLeave={() => {
        setHover(null)
        setTip(null)
      }}
    >
      <div role="group" aria-label={label} className="overflow-visible">
        <Sankey
          width={width}
          height={height}
          data={data}
          accessibilityLayer={false}
          nodeWidth={F.nodeWidth}
          nodePadding={small ? 10 : F.nodePadding}
          margin={{ ...F.margin, right: rightRoom, bottom: F.margin.bottom + 16 }} // room for the second line of a bottom label
          node={(props: unknown) => {
            const { x, y, width: w, height: h, index: i, payload } = props as { x: number; y: number; width: number; height: number; index: number; payload: { node: FlowNode } }
            const n = payload.node
            places.current.set(n.id, { x, y, w, h })
            const can = selectable(n)
            const inside = n.column < 2 && nodes.some((m) => m.column > n.column)
            const side = sideText?.(n)
            const tx = x + w + F.labelGap
            const ty = inside ? y + 12 : y + h / 2
            return (
              <g
                ref={(el) => {
                  if (el) refs.current.set(n.id, el)
                  else refs.current.delete(n.id)
                }}
                role="button"
                tabIndex={n.id === first ? 0 : -1}
                aria-label={`${n.label} ${valueText(n)}`}
                aria-disabled={can ? undefined : true}
                opacity={nodeOpacity(i)}
                style={{ cursor: can ? 'pointer' : 'default', outline: 'none', transition: `opacity ${motion.base}ms ${motion.easing}` }}
                className="group/node"
                onClick={() => can && onSelect(n.id)}
                onKeyDown={(e) => onKeyDown(e, n)}
                onMouseEnter={(e) => {
                  setHover({ kind: 'node', index: i })
                  onHover?.(n.id)
                  const pt = at(e)
                  showTip({ kind: 'node', node: n }, pt.x, pt.y)
                }}
                onMouseMove={(e) => {
                  const pt = at(e)
                  setTip((t) => (t ? { ...t, x: pt.x, y: pt.y } : t))
                }}
                onMouseLeave={() => {
                  setHover(null)
                  onHover?.(null)
                  setTip(null)
                }}
                onFocus={() => {
                  setFocusId(n.id)
                  setHover({ kind: 'node', index: i })
                  onHover?.(n.id)
                  showTip({ kind: 'node', node: n }, x + w + 8, y + Math.min(h, 40))
                }}
                onBlur={() => {
                  setHover(null)
                  onHover?.(null)
                  setTip(null)
                }}
              >
                <rect x={x} y={y} width={w} height={Math.max(h, F.minNodeHeight)} rx={F.nodeRadius} fill={colour(n.group)} />
                <rect x={x - 3} y={y - 3} width={w + 6} height={Math.max(h, F.minNodeHeight) + 6} rx={F.nodeRadius + 2} fill="none" stroke={p.accent} strokeWidth={2} className="opacity-0 group-focus-visible/node:opacity-100" />
                {inside ? (
                  <text x={tx} y={ty} fontSize={fontSize} fill={p.ink} style={textHalo}>
                    <tspan fontWeight={600}>{clip(n.label)}</tspan>
                    <tspan x={tx} dy={fontSize + 2} fill={p.muted}>
                      {valueText(n)}
                    </tspan>
                  </text>
                ) : (
                  <text x={tx} y={ty} dominantBaseline="middle" fontSize={fontSize} fill={p.ink} style={textHalo}>
                    {clip(n.label)} <tspan fill={p.muted}>{valueText(n)}</tspan>
                    {side && (
                      <tspan dx={12} fill={side.tone === 'danger' ? p.danger : side.tone === 'ok' ? p.ok : p.muted}>
                        {side.text}
                      </tspan>
                    )}
                  </text>
                )}
              </g>
            )
          }}
          link={(props: unknown) => {
            const { sourceX, targetX, sourceY, targetY, sourceControlX, targetControlX, linkWidth, index: i, payload } = props as {
              sourceX: number; targetX: number; sourceY: number; targetY: number; sourceControlX: number; targetControlX: number; linkWidth: number; index: number
              payload: { source: { node: FlowNode }; target: { node: FlowNode }; link: FlowLink }
            }
            const { source, target } = { source: payload.source.node, target: payload.target.node }
            const can = selectable(target)
            const t: FlowTarget = { kind: 'link', link: payload.link, source, target }
            return (
              <path
                d={`M${sourceX},${sourceY}C${sourceControlX},${sourceY} ${targetControlX},${targetY} ${targetX},${targetY}`}
                fill="none"
                stroke={colour(target.group)}
                strokeOpacity={linkOpacity(i)}
                strokeWidth={Math.max(linkWidth, 1)}
                aria-hidden="true"
                style={{ transition: `stroke-opacity ${motion.base}ms ${motion.easing}`, cursor: can ? 'pointer' : 'default' }}
                onClick={() => can && onSelect(target.id)}
                onMouseEnter={(e) => {
                  setHover({ kind: 'link', index: i })
                  onHover?.(target.id)
                  const pt = at(e)
                  showTip(t, pt.x, pt.y)
                }}
                onMouseMove={(e) => {
                  const pt = at(e)
                  setTip((v) => (v ? { ...v, x: pt.x, y: pt.y } : v))
                }}
                onMouseLeave={() => {
                  setHover(null)
                  onHover?.(null)
                  setTip(null)
                }}
              />
            )
          }}
        />
      </div>
      {tip && <Tooltip x={tip.x} y={tip.y} width={width} tip={tip.tip} />}
    </div>
  )
}

function Tooltip({ x, y, width, tip }: { x: number; y: number; width: number; tip: FlowTip }): ReactNode {
  const left = Math.min(Math.max(8, x + 14), Math.max(8, width - 260))
  return (
    <div role="tooltip" className="pointer-events-none absolute z-20 w-60 rounded-control bg-surface p-3 text-[13px] shadow-float" style={{ left, top: y + 14 }}>
      <p className="font-semibold text-ink">{tip.title}</p>
      <p className="figure mt-0.5 text-question text-ink">{tip.amount}</p>
      {tip.lines.map((l) => (
        <p key={l} className="mt-1 text-muted">
          {l}
        </p>
      ))}
      {tip.action && <p className="mt-1.5 font-semibold text-accent">{tip.action}</p>}
    </div>
  )
}
