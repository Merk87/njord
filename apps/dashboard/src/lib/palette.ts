// Single source of truth for colours (Corriente design system, see docs/design/corriente.md).
// The ThemeProvider writes these into CSS variables (camelCase keys become kebab-case, so
// `flowSaved` is `--color-flow-saved`) and palette.test.ts checks WCAG AA contrast for every
// pairing the UI uses.

export type Mode = 'light' | 'dark'

export interface Palette {
  // Surfaces and text
  page: string
  surface: string
  surface2: string
  line: string
  ink: string
  muted: string
  // The dimming layer behind sheets and dialogs. An 8-digit hex: the last pair is the opacity.
  scrim: string
  // One accent for actions and selection; status colours only for status
  accent: string
  ok: string
  danger: string
  warn: string
  // Chart series
  assets: string
  liabilities: string
  neutral: string
  // Money flow chart: where money comes from, and the three groups it ends up in
  flowSource: string
  flowHousing: string
  flowEveryday: string
  flowSaved: string
}

export const palette: Record<Mode, Palette> = {
  light: {
    page: '#f4f4f7', // Ice
    surface: '#ffffff',
    surface2: '#eeeef3',
    line: '#e2e2ea',
    ink: '#17171f',
    muted: '#5c5c6e',
    scrim: '#0a0a1070', // 44% of a near-black
    accent: '#5b3df5', // Electric violet
    ok: '#0f7a55',
    danger: '#c2361f',
    warn: '#8a4b00',
    assets: '#5b3df5',
    liabilities: '#c2361f',
    neutral: '#6b6b80',
    flowSource: '#5b3df5',
    flowHousing: '#2f6fe0',
    flowEveryday: '#c4610a',
    flowSaved: '#00838a',
  },
  dark: {
    page: '#0f0f14',
    surface: '#18181f',
    surface2: '#20202a',
    line: '#2e2e3a',
    ink: '#ededf3',
    muted: '#a3a3b5',
    scrim: '#000000a0', // 63% black: the page is already dark
    accent: '#9d8cff',
    ok: '#4fd1a0',
    danger: '#ff7d6b',
    warn: '#f2b04b',
    assets: '#9d8cff',
    liabilities: '#ff7d6b',
    neutral: '#8e8ea3',
    flowSource: '#9d8cff',
    flowHousing: '#6aa8ff',
    flowEveryday: '#f29a4a',
    flowSaved: '#3cc8c8',
  },
}

// One colour per household member, in the order members were created. Eight slots cover any
// household Njord supports; they differ in lightness as well as hue. Written as
// --color-member-1 … --color-member-8.
export const members: Record<Mode, readonly string[]> = {
  light: ['#5b3df5', '#d0306e', '#00838a', '#c4610a', '#2f6fe0', '#6b8f00', '#a23cc9', '#5e5e73'],
  dark: ['#9d8cff', '#ff7fae', '#3cc8c8', '#ffa552', '#6aa8ff', '#b7d85a', '#d58cff', '#a3a3b5'],
}


function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
