import { formatWhole } from '../../lib/money'
import type { FlowLink, FlowNode } from '../../types'
import type { FlowTarget, FlowTip } from './FlowSankey'

// Words for the money flow: period names, shares and how a figure compares with a usual month.
// Shares and differences are formatting of figures the server sent, never new totals.

const monthName = new Intl.DateTimeFormat('en-GB', { month: 'long', timeZone: 'UTC' })
const monthOf = (iso: string) => monthName.format(new Date(`${iso.slice(0, 10)}T00:00:00Z`))

export function periodWords(when: { months: number; end: string }) {
  if (when.months === 1) {
    const m = monthOf(when.end)
    return { name: m, usual: `a usual ${m}`, possessive: `${m}’s` }
  }
  return { name: `the last ${when.months} months`, usual: 'a usual month', possessive: `the last ${when.months} months’` }
}

export const shareOf = (part: number, whole: number) => (whole > 0 ? Math.round((part * 100) / whole) : 0)

// More spending than usual is the warning colour; more money in is the good one. Always signed and
// in words, so colour is never the only signal.
export function vsUsual(node: Pick<FlowNode, 'value_minor' | 'usual_minor' | 'column'>, currency: string, usual: string) {
  if (node.usual_minor === null || node.usual_minor === undefined) return null
  const diff = node.value_minor - node.usual_minor
  const isIncome = node.column === 0
  const amount = formatWhole(Math.abs(diff), currency)
  if (amount === formatWhole(0, currency)) return { sentence: `About the same as ${usual}.`, short: 'as usual', tone: 'muted' as const }
  const more = diff > 0
  return {
    sentence: `${amount} ${more ? 'more' : 'less'} than ${usual}.`,
    short: `${formatWhole(diff, currency, { sign: true })} vs usual`,
    tone: (more === isIncome ? 'ok' : 'danger') as 'ok' | 'danger',
  }
}

export interface FlowContext {
  nodes: readonly FlowNode[]
  links: readonly FlowLink[]
  allMinor: number
  currency: string
  when: { months: number; end: string }
}

// The node a node receives most of its money from, for "36% of everyday spending".
function parentOf(node: FlowNode, ctx: FlowContext): FlowNode | null {
  const into = ctx.links.filter((l) => l.target === node.id).sort((a, b) => b.value_minor - a.value_minor)
  if (into.length !== 1) return null
  return ctx.nodes.find((n) => n.id === into[0].source) ?? null
}

export function describeTarget(target: FlowTarget, ctx: FlowContext, canFollow: boolean): FlowTip {
  const words = periodWords(ctx.when)
  const isLink = target.kind === 'link'
  const node = isLink ? target.target : target.node
  const value = isLink ? target.link.value_minor : target.node.value_minor
  const parent = isLink ? target.source : parentOf(node, ctx)
  const shares = [
    parent && parent.column > 0 ? `${shareOf(value, parent.value_minor)}% of ${parent.label.toLowerCase()}` : null,
    `${shareOf(value, ctx.allMinor)}% of all money in`,
  ].filter(Boolean)
  const lines = [`${shares.join(', ')}.`]
  // A band carries the target's usual only when it is the target's whole value.
  const usual = !isLink || value === node.value_minor ? vsUsual(node, ctx.currency, words.usual) : null
  if (usual) lines.push(usual.sentence)
  return {
    title: isLink ? `${target.source.label} → ${target.target.label}` : node.label,
    amount: formatWhole(value, ctx.currency),
    lines,
    action: canFollow ? 'Select to follow it' : undefined,
  }
}
