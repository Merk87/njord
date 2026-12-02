import { describe, expect, it } from 'vitest'
import type { FlowFocus, FlowReport } from '../types'
import { canonical, flowChildren, linkRoutes, seedRoutes, type DemoFacts } from './routes'

const facts: DemoFacts = {
  today: '2026-12-02',
  members: [1, 2],
  accounts: [
    { id: 1, type: 'current' },
    { id: 7, type: 'mortgage' },
  ],
  newestFlowMonth: '2026-11',
  categories: ['Food', 'Eating out'],
}

describe('the routes a visitor can reach', () => {
  const seeds = new Set(seedRoutes(facts))

  it('covers every page, for the household and each person', () => {
    for (const r of ['/', '/flow', '/inbox', '/accounts', '/markets', '/transactions', '/transactions/spending', '/cash-plan', '/plan', '/settings/household', '/settings/data', '/more']) {
      expect(seeds).toContain(r)
    }
    expect(seeds).toContain('/?view=member%3A2')
    expect(seeds).toContain('/transactions/spending?months=24&view=member%3A1')
  })

  it('covers the choices a page offers with its own controls', () => {
    expect(seeds).toContain('/?flow=previous&range=All')
    expect(seeds).toContain('/flow?end=2026-10-31')
    expect(seeds).toContain('/flow?end=2025-11-30&period=year&view=member%3A1')
    expect(seeds).toContain('/accounts?by=institution')
    expect(seeds).toContain('/accounts/1?month=2025-12&tab=activity')
    expect(seeds).toContain('/accounts/7?tab=repayment')
    expect(seeds).toContain('/cash-plan?account=1&days=90')
    expect(seeds).toContain('/plan?tab=forecast&years=10')
    expect(seeds).toContain('/plan?tab=scheduled')
    expect(seeds).toContain('/transactions?account=7')
    expect(seeds).toContain('/transactions?month=2026-11')
    expect(seeds).toContain('/transactions?category=Eating+out')
    expect(seeds).toContain('/transactions?needs=category')
    expect(seeds).toContain('/transactions?account=1&month=2026-10')
    expect(seeds).toContain('/transactions?category=Eating+out&month=2026-11')
    expect(seeds).toContain('/inbox?month=2026-10&step=3')
  })

  it('never asks for free text, which the demo cannot answer', () => {
    expect([...seeds].some((r) => /[?&]q=/.test(r))).toBe(false)
  })

  it('writes each route one way only', () => {
    expect(canonical('/flow?period=year&end=2026-10-31')).toBe(canonical('/flow?end=2026-10-31&period=year'))
    expect(canonical('/flow?payee=Corner%20Grocer%20%26%20Co')).toBe('/flow?payee=Corner+Grocer+%26+Co')
    expect(canonical('/')).toBe('/')
  })
})

describe('following Money flow down', () => {
  const report = { nodes: [{ id: 'src:Alex salary' }, { id: 'grp:everyday' }, { id: 'dst:everyday:Food' }] } as unknown as FlowReport
  const focus = { nodes: [{ id: 'dst:everyday:Food' }, { id: 'pay:everyday:Food:Corner Grocer & Co' }, { id: 'pay:everyday:Food:Market' }] } as unknown as FlowFocus

  it('opens every node of the chart, keeping the period and the person', () => {
    expect(flowChildren('/flow?end=2026-10-31&view=member%3A1', report, null)).toEqual([
      '/flow?end=2026-10-31&node=src%3AAlex+salary&view=member%3A1',
      '/flow?end=2026-10-31&node=grp%3Aeveryday&view=member%3A1',
      '/flow?end=2026-10-31&node=dst%3Aeveryday%3AFood&view=member%3A1',
    ])
  })

  it('opens every payee of a category', () => {
    expect(flowChildren('/flow?node=dst%3Aeveryday%3AFood', null, focus)).toEqual([
      '/flow?node=dst%3Aeveryday%3AFood&payee=Corner+Grocer+%26+Co',
      '/flow?node=dst%3Aeveryday%3AFood&payee=Market',
    ])
  })

  it('stops at a payee and outside Money flow', () => {
    expect(flowChildren('/flow?node=dst%3Aeveryday%3AFood&payee=Market', report, focus)).toEqual([])
    expect(flowChildren('/', report, focus)).toEqual([])
  })
})

describe('links on a page', () => {
  it('keeps the app’s own pages, without free text or downloads', () => {
    expect(linkRoutes(['/transactions?month=2026-11&category=Food', '/api/export/json', 'https://github.com/Merk87/njord', '/transactions?q=tesco', '#content', '/accounts/3', '//elsewhere.example/x'])).toEqual([
      '/transactions?category=Food&month=2026-11',
      '/accounts/3',
    ])
  })
})
