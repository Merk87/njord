import type { FlowFocus, FlowNode, FlowReport } from '../../types'

// The drill-down levels of Money flow and their addresses.
//   0  all money          no node
//   1  a group            node=grp:everyday
//   2  a category         node=dst:everyday:Food
//   3  a payee            node=dst:everyday:Food & payee=Corner Grocer
//   source                node=src:Alex salary

export type Level = 'all' | 'source' | 'group' | 'category' | 'payee'

export function levelOf(node: string | null, payee: string | null): Level {
  if (!node) return 'all'
  if (node.startsWith('src:')) return 'source'
  if (node.startsWith('grp:')) return 'group'
  return payee ? 'payee' : 'category'
}

// One level up: payee → its category, category → its group, group or source → all money.
export function parentOf(node: string | null, payee: string | null): { node: string | null; payee: string | null } {
  if (payee) return { node, payee: null }
  if (node?.startsWith('dst:')) return { node: `grp:${node.split(':')[1]}`, payee: null }
  return { node: null, payee: null }
}

// The payee a payee node stands for, from its id: pay:<group>:<category>:<payee>.
export function payeeOf(focusNode: string, payeeNodeId: string): string | null {
  const prefix = `pay:${focusNode.slice(4)}:`
  return payeeNodeId.startsWith(prefix) ? payeeNodeId.slice(prefix.length) : null
}
export const payeeNodeId = (focusNode: string, payee: string) => `pay:${focusNode.slice(4)}:${payee}`

// The label a node id carries when the server has not drawn it (a fallback note, a trail chip).
export function labelOfId(id: string): string {
  const parts = id.split(':')
  if (parts[0] === 'grp') return { housing: 'Bills and housing', everyday: 'Everyday spending', saved: 'Saved and invested' }[parts[1]] ?? parts[1]
  if (parts[0] === 'src') return parts.slice(1).join(':')
  return parts.slice(2).join(':')
}

// Rows for "View as table": from, to, amount and the share of the node it comes from.
export function tableRows(graph: Pick<FlowReport, 'nodes' | 'links'>) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]))
  return graph.links.map((l) => ({ from: byId.get(l.source), to: byId.get(l.target), value: l.value_minor }))
    .filter((r): r is { from: FlowNode; to: FlowNode; value: number } => !!r.from && !!r.to)
}

// What the chart draws at each level. At a payee level it is the category's chart.
export function graphOf(level: Level, report: FlowReport | null, focus: FlowFocus | null) {
  if (level === 'all') return report
  return focus
}
