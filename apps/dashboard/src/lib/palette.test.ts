import { describe, expect, it } from 'vitest'
import { contrastRatio, members, palette } from './palette'

describe('contrastRatio', () => {
  it('matches the WCAG reference values', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 1)
    expect(contrastRatio('#777777', '#ffffff')).toBeCloseTo(4.48, 1)
  })
})

describe.each(['light', 'dark'] as const)('%s theme palette meets WCAG AA', (mode) => {
  const p = palette[mode]
  it('has readable text on page and surface backgrounds (4.5:1)', () => {
    for (const bg of [p.page, p.surface, p.surface2]) {
      expect(contrastRatio(p.ink, bg)).toBeGreaterThanOrEqual(4.5)
      expect(contrastRatio(p.muted, bg)).toBeGreaterThanOrEqual(4.5)
    }
  })
  it('has readable status text on the surface (4.5:1)', () => {
    for (const colour of [p.ok, p.danger, p.warn, p.accent]) {
      expect(contrastRatio(colour, p.surface)).toBeGreaterThanOrEqual(4.5)
    }
  })
  it('has chart colours distinguishable from the surface (3:1)', () => {
    for (const colour of [p.assets, p.liabilities, p.neutral, p.exposure]) {
      expect(contrastRatio(colour, p.surface)).toBeGreaterThanOrEqual(3)
    }
  })
  it('keeps the chart series distinct from each other', () => {
    const colours = [p.assets, p.liabilities, p.neutral, p.exposure]
    expect(new Set(colours).size).toBe(colours.length)
  })
})

describe.each(['light', 'dark'] as const)('%s Corriente data colours', (mode) => {
  const p = palette[mode]
  it('draws money-flow nodes that stand out from the surface (3:1) and from each other', () => {
    const flow = [p.flowSource, p.flowHousing, p.flowEveryday, p.flowSaved]
    for (const colour of flow) expect(contrastRatio(colour, p.surface)).toBeGreaterThanOrEqual(3)
    expect(new Set(flow).size).toBe(flow.length)
  })
  it('has eight distinct member colours, each visible on the surface (3:1)', () => {
    expect(members[mode]).toHaveLength(8)
    expect(new Set(members[mode]).size).toBe(8)
    for (const colour of members[mode]) expect(contrastRatio(colour, p.surface)).toBeGreaterThanOrEqual(3)
  })
  it('keeps text on the accent readable, for primary buttons (4.5:1)', () => {
    expect(contrastRatio(p.page, p.accent)).toBeGreaterThanOrEqual(4.5)
  })
})
