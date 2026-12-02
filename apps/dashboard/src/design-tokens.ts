// Corriente design tokens other than colour (colour lives in lib/palette.ts so the contrast
// test can check it). Tailwind utilities for these come from the @theme block in index.css;
// keep the two in step. Reference: docs/design/corriente.md.

export const font = {
  // Self-hosted, never from a CDN: Njord runs locally and makes no third-party requests.
  sans: "'Instrument Sans Variable', 'Instrument Sans', ui-sans-serif, system-ui, sans-serif",
  serif: "'Source Serif 4 Variable', 'Source Serif 4', ui-serif, Georgia, serif",
  // The one family the whole app uses. Never mix the two; switch here and in --font-brand (index.css).
  brand: 'sans' as 'sans' | 'serif',
  // Figures use the same family at its normal width (no longer narrowed: see index.css).
  displayStretch: '100%',
  numberStretch: '100%',
} as const

// Type scale (px). Line heights follow in index.css.
export const text = {
  display: 64, // the one headline number on a page (net worth)
  title: 24, // page title
  question: 20, // the ask bar
  heading: 15, // tile and section titles
  body: 15,
  small: 13,
  label: 12, // chart labels, never smaller
} as const

// 4px base. Tiles sit 16px apart; tile padding is 24px horizontally, 22px vertically.
export const space = [0, 4, 8, 12, 16, 24, 32, 48, 64] as const

export const radius = {
  control: 12, // buttons, inputs, selects
  pill: 999, // segmented controls, chips, the main nav
  tile: 24, // grid tiles
  mark: 3, // chart nodes and bars
} as const

export const shadow = {
  tile: '0 1px 2px rgba(23, 23, 31, 0.05)',
  float: '0 12px 32px -12px rgba(23, 23, 31, 0.28)', // menus, tooltips, the ask bar results
} as const

export const motion = {
  fast: 120, // hover, press
  base: 200, // open, expand, a chart period change
  easing: 'cubic-bezier(0.2, 0, 0, 1)',
} as const

export const layout = {
  columns: 12,
  gap: 16,
  maxWidth: 1440,
  pagePadding: 32,
} as const

// Window size classes (CSS px). Utilities: `medium:`, `expanded:`, `large:` (index.css).
// compact  < 600   phones, folded foldables      4 columns, 12 gap, 16 margin, bottom tab bar
// medium   600-839 tablet portrait, open foldable 8 columns, 16 gap, 24 margin, top pill nav (4 pages + More)
// expanded 840-1199 tablet landscape            12 columns, 16 gap, 24 margin, top pill nav (6 pages + More)
// large    >= 1200 desktop                       12 columns, 16 gap, 32 margin, top pill nav (6 pages + More)
export const breakpoint = { medium: 600, expanded: 840, large: 1200 } as const
export const sizeClass = {
  compact: { columns: 4, gap: 12, margin: 16, tileRadius: 20, tilePadding: 18, display: 48 },
  medium: { columns: 8, gap: 16, margin: 24, tileRadius: 24, tilePadding: 24, display: 56 },
  expanded: { columns: 12, gap: 16, margin: 24, tileRadius: 24, tilePadding: 24, display: 64 },
  large: { columns: 12, gap: 16, margin: 32, tileRadius: 24, tilePadding: 24, display: 64 },
} as const
// Touch targets are never smaller than this, at any size.
export const minTarget = 44

// Money flow chart (the Sankey on Overview). Column 0: where money came from; column 1: the three
// groups; column 2: where it ended up. Links take the colour of the group they feed.
export const flowChart = {
  height: 440,
  nodeWidth: 12,
  nodePadding: 14,
  nodeRadius: radius.mark,
  minNodeHeight: 2,
  linkOpacity: 0.28,
  linkOpacityActive: 0.55, // the link or node under the pointer and everything it connects to
  linkOpacityMuted: 0.08, // everything else while one is active
  labelGap: 8,
  labelSize: text.label,
  labelRoom: 190, // right margin kept free for the last column's labels
  margin: { top: 8, right: 190, bottom: 8, left: 8 },
  // Below breakpoint.medium the chart drops the last column: sources to the three groups only,
  // with the groups listed underneath (and the From/To table still one tap away).
  compact: { height: 240, margin: { top: 8, right: 120, bottom: 8, left: 8 } },
} as const

export type FlowGroup = 'housing' | 'everyday' | 'saved'
