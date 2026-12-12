---
name: corriente
description: Use when building or changing any Njord dashboard UI, chart, colour, font or layout, so it follows the Corriente design system and its tokens.
---

# Corriente: building Njord UI

Read `docs/design/corriente.md` before designing anything new. This skill is the short version.

## Where tokens come from

- Colour: `apps/dashboard/src/lib/palette.ts` only. In JSX use Tailwind utilities (`bg-surface`, `text-muted`, `bg-accent`, `text-flow-saved`, `bg-member-3`). In SVG and Recharts use `usePalette()` from `src/theme.tsx`.
- Everything else: `apps/dashboard/src/design-tokens.ts` (`text`, `space`, `radius`, `shadow`, `motion`, `layout`, `flowChart`) and the matching utilities in `src/index.css` (`rounded-control`, `rounded-tile`, `rounded-tile-compact`, `rounded-mark`, `p-tile-compact`, `max-w-page`, `shadow-tile`, `shadow-float`, `ease-corriente`, `text-display`, `text-title`, `text-heading`, `text-small`, `text-label`, `.figure`, `.figure-display`).

Never write a hex value, an rgba colour or a pixel radius in a component.

## Adding or changing a colour

1. Add the key to the `Palette` interface and to both `light` and `dark` in `palette.ts`.
2. Add `--color-<kebab-key>` with the light value to `@theme` in `index.css`.
3. Add a contrast assertion to `palette.test.ts` (4.5:1 for text, 3:1 for marks and large text).
4. Run `pnpm vitest run src/lib/palette.test.ts src/theme.test.tsx`.

## Rules that are easy to break

- One accented thing per view. The accent is for the primary action, focus and selection.
- Radii carry hierarchy: controls 12, pills full, tiles 24, chart marks 3.
- Tiles have no border; only floating layers use `shadow-float`.
- Figures use `.figure`; the page's single headline number uses `.figure-display`.
- Lists with several values per row are tables: build them with `RowTable` (grid + subgrid) so every column lines up from row to row; text left, figures right, "–" for a missing amount, columns that respond to the tile's width (container queries), not the screen's.
- Charts: labels at least 12px, every chart with a table view (`TableToggle` and `DataTable` from `components/charts/TableView.tsx`), amounts signed so colour is never the only signal.
- Members are colours by index (`memberBg(personIndex(people, id))`, `--color-member-1..8`), never by name. Households can have any number of people.
- Motion only in response to the person; 120ms hover, 200ms open or change.
- UK English, sentence case, no all-caps labels or eyebrows.
- No magazine, editorial or print styling.

## Screen sizes and modes

- Four size classes: compact (<600, bottom tab bar, 4 columns), medium (600-839, 8 columns), expanded (840-1199) and large (1200+), both 12 columns. Use `medium:`, `expanded:`, `large:` and `spanning:` (open foldables: two panes, nothing on the hinge).
- Every screen works in light and dark: only use palette tokens and it follows.

## The money flow chart

`components/flow/FlowSankey.tsx` (the Overview's `FlowTile` and the Money flow page use it). Links take the colour of the group they feed (`flowHousing`, `flowEveryday`, `flowSaved`); sources use `flowSource`. Geometry, opacities and label room come from `flowChart` in `design-tokens.ts`. On compact screens it shows only sources and the three groups. Keep the hover highlight, the empty and error copy, and the table fallback when changing it.

## Fonts

One family for the whole app, chosen by `--font-brand` in `index.css` (Instrument Sans by default, Source Serif 4 as the alternative). Never set `font-sans` or `font-serif` on a component and never mix the two; components inherit.

Self-hosted through Fontsource: `@fontsource-variable/instrument-sans` is installed and imported in `src/main.tsx`; switching to Source Serif 4 means adding `@fontsource-variable/source-serif-4` the same way. Never add a font CDN link: Njord makes no third-party requests.
