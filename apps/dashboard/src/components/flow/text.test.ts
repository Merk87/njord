import { describe, expect, it } from 'vitest'
import type { FlowLink, FlowNode } from '../../types'
import { describeTarget, periodWords, shareOf, vsUsual } from './text'

const nodes: FlowNode[] = [
  { id: 'src:Alex salary', label: 'Alex salary', column: 0, group: null, value_minor: 390000 },
  { id: 'grp:everyday', label: 'Everyday spending', column: 1, group: 'everyday', value_minor: 169200 },
  { id: 'dst:everyday:Food', label: 'Food', column: 2, group: 'everyday', value_minor: 61200, usual_minor: 56000, vs_usual_minor: 5200 },
]
const links: FlowLink[] = [
  { source: 'src:Alex salary', target: 'grp:everyday', value_minor: 169200 },
  { source: 'grp:everyday', target: 'dst:everyday:Food', value_minor: 61200 },
]
const ctx = { nodes, links, allMinor: 735000, currency: 'GBP', when: { months: 1, end: '2026-11-30' } }

describe('flow wording', () => {
  it('names the period', () => {
    expect(periodWords({ months: 1, end: '2026-11-30' })).toEqual({ name: 'November', usual: 'a usual November', possessive: 'November’s' })
    expect(periodWords({ months: 12, end: '2026-11-30' }).name).toBe('the last 12 months')
  })

  it('rounds shares to whole percent and never divides by zero', () => {
    expect(shareOf(61200, 169200)).toBe(36)
    expect(shareOf(1, 0)).toBe(0)
  })

  it('says how a value compares with a usual month, in words and with a sign', () => {
    expect(vsUsual({ ...nodes[2] }, 'GBP', 'a usual November')).toEqual({ sentence: '£52 more than a usual November.', short: '+£52 vs usual', tone: 'danger' })
    expect(vsUsual({ ...nodes[2], vs_usual_minor: -5600 }, 'GBP', 'a usual November')).toEqual({ sentence: '£56 less than a usual November.', short: '−£56 vs usual', tone: 'ok' })
    expect(vsUsual({ ...nodes[2], vs_usual_minor: null }, 'GBP', 'a usual November')).toBeNull()
  })

  it('treats money in the other way round: more is good', () => {
    expect(vsUsual({ ...nodes[0], vs_usual_minor: 10000 }, 'GBP', 'a usual November')?.tone).toBe('ok')
  })

  it('describes a band with its share of the parent, of all money in, and against usual', () => {
    const tip = describeTarget({ kind: 'link', link: links[1], source: nodes[1], target: nodes[2] }, ctx, true)
    expect(tip).toEqual({
      title: 'Everyday spending → Food',
      amount: '£612',
      lines: ['36% of everyday spending, 8% of all money in.', '£52 more than a usual November.'],
      action: 'Select to follow it',
    })
  })

  it('describes a source by its share of all money in only', () => {
    const tip = describeTarget({ kind: 'node', node: nodes[0] }, ctx, false)
    expect(tip.lines).toEqual(['53% of all money in.'])
    expect(tip.action).toBeUndefined()
  })
})
