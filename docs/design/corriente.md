# Corriente: the Njord design system

Corriente ("current") is how Njord looks and feels. It is built for one job: letting a household of any size, in any country, see where its money is and where it went, without the dashboard looking like every other finance template.

Its character comes from three choices:

1. **A cool, quiet ground with one electric accent.** Ice-grey page, white tiles, near-black ink, and an electric violet that marks the one thing you can act on.
2. **One type family, two widths.** One family for everything (Instrument Sans by default, Source Serif 4 as the tokenised alternative). Figures use the same family at its normal width, semibold and tabular, so numbers line up without switching to a mono or a second face.
3. **The money flow chart as the centrepiece.** Most finance apps show balances; Njord also shows movement. The flow chart is the one place where the system spends its colour.

Everything else stays disciplined so those three things can be seen.

## Where the tokens live

| What | File | Notes |
| --- | --- | --- |
| Colour, light and dark | `apps/dashboard/src/lib/palette.ts` | Single source. `palette.test.ts` checks WCAG contrast for every pair that matters. |
| Colour as CSS variables | `apps/dashboard/src/theme.tsx` | `applyTheme` writes `--color-<kebab-key>` and `--color-member-1..8` for the active mode. |
| Tailwind utilities | `apps/dashboard/src/index.css` (`@theme`) | Light values as defaults, so utilities exist at build time. Keep in step with `palette.ts`. |
| Type, space, radius, shadow, motion, layout, flow chart | `apps/dashboard/src/design-tokens.ts` | For code that cannot use a class (SVG, Recharts props). |

Rule: **no raw hex values or pixel radii in components.** Use a Tailwind utility (`bg-surface`, `rounded-tile`) or, inside charts, `usePalette()` plus `design-tokens.ts`.

## Colour

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `page` | `#f4f4f7` | `#0f0f14` | Page background (Ice) |
| `surface` | `#ffffff` | `#18181f` | Tiles, menus |
| `surface2` | `#eeeef3` | `#20202a` | Inset areas, inactive segments, table stripes |
| `line` | `#e2e2ea` | `#2e2e3a` | Dividers and input borders. Tiles have no border. |
| `ink` | `#17171f` | `#ededf3` | Text and figures |
| `muted` | `#5c5c6e` | `#a3a3b5` | Secondary text. Passes 4.5:1 on `page`, `surface` and `surface2`. |
| `scrim` | `#0a0a1070` | `#000000a0` | The dimming layer behind a sheet or dialog (`Modal`). An 8-digit hex: the last pair is the opacity (44%, 63%). Not for text. |
| `accent` | `#5b3df5` | `#9d8cff` | Electric violet. Primary action, focus ring, selection. One accented thing per view. |
| `ok` | `#0f7a55` | `#4fd1a0` | Gains, success |
| `danger` | `#c2361f` | `#ff7d6b` | Losses, errors, destructive actions |
| `warn` | `#8a4b00` | `#f2b04b` | Something needs attention (an uncategorised payee, a stale balance) |
| `assets` / `liabilities` | accent / danger | accent / danger | Net-worth charts |
| `neutral` | `#6b6b80` | `#8e8ea3` | Data that is neither good nor bad |
| `exposure` | `#007f86` | `#3cc8c8` | Market exposure series |

Colour carries meaning, never decoration. Red and green are never the only signal: amounts always carry a sign (`+£328`, `−£258`) and charts keep a table fallback.

### Household members

Njord is for any household, so member colours are a list of eight, not names. `memberBg(index)` (with `personIndex(people, id)` for a person's position) cycles through them; the CSS variables are `--color-member-1` to `--color-member-8`, and SVG and charts read `members[mode]` from `palette.ts`.

| # | Light | Dark |
| --- | --- | --- |
| 1 | `#5b3df5` | `#9d8cff` |
| 2 | `#d0306e` | `#ff7fae` |
| 3 | `#00838a` | `#3cc8c8` |
| 4 | `#c4610a` | `#ffa552` |
| 5 | `#2f6fe0` | `#6aa8ff` |
| 6 | `#6b8f00` | `#b7d85a` |
| 7 | `#a23cc9` | `#d58cff` |
| 8 | `#5e5e73` | `#a3a3b5` |

Every member colour reaches 3:1 on `surface` (tested). Joint ownership is not a ninth colour: show it with the members' dots side by side, or with `neutral`.

## Type

Corriente uses **one family for the whole app**, never two on the same screen. Both candidates are tokenised so the owner can switch without touching components:

- **Instrument Sans** (OFL-1.1), `--font-sans`. The default.
- **Source Serif 4** (OFL-1.1), `--font-serif`.
- `--font-brand` in `index.css` (and `font.brand` in `design-tokens.ts`) picks which one the app uses. Tailwind's default family follows it. Components never name a family directly: they inherit, so switching is one line.

`.figure` and `.figure-display` keep the family's normal width (they were narrowed with the width axis until December 2026; with the system font that read as compressed).
- Mono only for code and file names.

| Token | Size / line height | Use |
| --- | --- | --- |
| `text-display` | 64 / 1, −0.02em | The one headline number on a page. Pair with `.figure-display`. |
| `text-title` | 24 | Page title |
| `text-question` | 20 | The ask bar |
| `text-heading` | 15, semibold | Tile and section titles |
| body | 15 | Running text |
| `text-small` | 13 | Notes and secondary lines under a figure |
| `text-label` | 12 | Chart labels and axis ticks. Nothing smaller. |

Figures: add `.figure` (semibold, tabular). Sentence case everywhere. No all-caps labels, no eyebrow text above headings.

### Lists and tables

Any list that shows more than one thing per row is a table, and its columns line up from row to row.

- Build it with `RowTable` (`components/ui/RowTable.tsx`): the list is the grid and every row a subgrid of it (`ROW`), so each cell sits in the same column on every row. Never size a row's cells on their own with flex, or one long amount moves everything else in that row.
- Text columns align left, figures right (`.figure`, tabular). A missing amount is "–" in its column and a missing date is left blank; either way the cell stays, so the row keeps its shape.
- Lists that sit one under another (the groups on Accounts) use the same fixed tracks, so they line up with each other too.
- Columns answer to the box, not the screen: the list is a container, and a column that does not fit is dropped when the tile is narrow, from the cells and from the template at the same container width, wherever the tile sits.
- Text never pushes a column. The name takes the flexible column and wraps inside it; a fixed column truncates, with the whole text in `title`.

### Fonts are self-hosted

Njord runs locally and makes no third-party requests (`index.html` sets `no-referrer`; there is no CDN). Instrument Sans ships with the app as `@fontsource-variable/instrument-sans`, imported in `src/main.tsx` before `index.css`. To switch the app to Source Serif 4, add `@fontsource-variable/source-serif-4`, import it the same way and point `--font-brand` at `--font-serif`. Both fonts are SIL OFL-1.1 and the packages are MIT, compatible with AGPL-3.0-only. Until a family is installed its stack falls back to the system face.

## Space, shape, depth

- **Spacing:** 4px base, scale `0 4 8 12 16 24 32 48 64`.
- **Layout:** 12-column bento grid, 16px gutters, 32px page padding, 1440px maximum width (`max-w-page`). Tiles span 3, 4, 6, 8 or 12 columns; the flow chart takes 8 or 12.
- **Radius:** `rounded-control` 12px for buttons, inputs and selects; `rounded-full` for pills (main nav, segmented controls, chips); `rounded-tile` 24px for grid tiles; `rounded-mark` 3px for chart nodes and bars. The difference between them is part of the hierarchy, so do not flatten them into one value.
- **Depth:** tiles use `shadow-tile` (barely there) and no border; floating things (menus, tooltips, ask-bar results) use `shadow-float`. Nothing else casts a shadow.

## Screen sizes

Corriente is one system across four window size classes (`breakpoint` and `sizeClass` in `design-tokens.ts`; Tailwind variants `medium:`, `expanded:`, `large:`).

| Class | Width | Devices | Grid | Navigation |
| --- | --- | --- | --- | --- |
| compact | under 600 | phones, folded foldables | 4 columns, 12 gap, 16 margin | bottom tab bar: Overview, Inbox, Accounts, Transactions, More |
| medium | 600 to 839 | tablet portrait, open foldables | 8 columns, 16 gap, 24 margin | bottom tab bar, as on compact |
| expanded | 840 to 1199 | tablet landscape | 12 columns, 16 gap, 24 margin | top pill: Overview, Inbox, Accounts, Markets, Transactions, Cash plan, Plan; Settings as a gear |
| large | 1200 and up | desktop | 12 columns, 16 gap, 32 margin | as expanded |

- On compact screens tiles stack in one column with a 20px radius and 18px padding (`rounded-tile-compact`, `p-tile-compact`), the headline number drops to 48px, the ask bar becomes a full-width pill and the household switch collapses to the members' colour dots.
- The flow chart has a compact form: sources to the three groups only, with the groups listed underneath as rows that open the detail. The From/To table stays available.
- **Foldables.** Folded, they are compact. Open with a vertical hinge (`spanning:` variant, `@media (horizontal-viewport-segments: 2)`), the page splits into two panes: summary on the first, the flow chart and people on the second. Nothing is placed on the hinge; use `env(viewport-segment-width 0 0)` for the first pane. The tab bar sits on the second pane.
- Touch targets are at least 44px (`minTarget`) everywhere; the tab bar items are 48px.

## Light and dark

Every token has a light and a dark value (`palette.ts`), and every screen is designed in both. Dark is the same system with the lights down: page `#0f0f14`, tiles `#18181f`, lighter tints of the same accent and data colours, and text on the accent or on ink switches to the page colour. Shadows become a soft black instead of a grey. Never design a screen in one mode only.

## Motion

`motion.fast` 120ms for hover and press, `motion.base` 200ms for opening, expanding and chart changes, easing `ease-corriente` (`cubic-bezier(0.2, 0, 0, 1)`). Motion only answers something the person did. No entrance animations. `prefers-reduced-motion` turns transitions off globally in `index.css`.

## Components

Hand-written in `components/ui` (ADR 0007), styled from the tokens:

- `Button`: `rounded-control`, semibold. The primary variant is the accent; at most one per view. `strong` (`bg-ink text-page`) is a step below it, for the secondary actions on a page whose accent is taken (the start page's file cards).
- `Card`: the bento tile. `rounded-tile`, `bg-surface`, `shadow-tile`, no border.
- `Badge`: a pill.
- `Input`, `Select` (with `Label` around them): `rounded-control`, `border-line`, focus ring in `accent`.
- Segmented controls (period pickers, view switches): a row of pills; the selected one is `bg-ink text-page`, the rest `bg-surface-2 text-muted`. Use `aria-pressed`.

## The money flow chart

`components/flow/FlowSankey.tsx`, tokens in `design-tokens.ts` (`flowChart`). The backend computes the flow (`/reports/flow`, and `/reports/flow/focus` and `/reports/flow/detail` for the levels below); the chart only draws it. The Overview shows it in `pages/overview/FlowTile.tsx`; Money flow (`pages/flow/MoneyFlow.tsx`) follows it down to single payments.

**Anatomy**

1. Header: a sentence title (`Where November went`, or `Where the last 12 months went`), then one line of context (`£6,840 came in. Transfers between your own accounts are left out.`).
2. Period segmented control: the latest month and the one before, by name (November, October), and Last 12 months.
3. A three-column Sankey:
   - column 0, where money came from (salary, rent received, interest), in `flowSource`;
   - column 1, the three groups: **housing** (`flowHousing`), **everyday** (`flowEveryday`), **saved** (`flowSaved`);
   - column 2, where it ended up (categories, savings accounts, debt paid down).
4. Labels to the right of each node: name and amount, `text-label`, `ink`. 190px of right margin is kept for the last column's labels.

**Colour rule.** A link takes the colour of the group it feeds, so the eye can follow money to where it went. Source nodes are violet; everything downstream inherits its group colour. All four flow colours reach 3:1 on `surface` and are distinct from each other in both modes (tested).

**Shape.** Nodes 12px wide, 14px apart, `radius.mark` corners, at least 2px tall. Links at 28% opacity.

**Interaction.** Pointing at a node or link raises it and everything it touches to 55% and drops the rest to 8%; unrelated nodes fade to 35%. The transition uses `motion.base`. The tooltip names the path (`Salary to Housing`) and the amount.

**States.**

- Loading a new period: the existing chart dims to 60% until the new one arrives; no spinner.
- Empty: a short line and an "Add a statement" action to the Inbox (`EmptyState`).
- Error: `Could not load this.` with "Try again" (`ErrorState`, `role="alert"`); the reason is read out to screen readers. In the public demo it says `Not part of the demo`.

**Accessibility.** Every chart has a table view (`TableToggle` and `DataTable` in `components/charts/TableView.tsx`); the flow's is a From / To / Amount table. Colour is never the only carrier: every node is labelled with its name and amount.

## Writing

UK English, sentence case, plain verbs. Name things as the household thinks of them ("Where November went", "Close November"), not as the system stores them. Errors say what happened and what to do. A button says exactly what it does, and the result uses the same verb.

## What Corriente is not

- Not a magazine or editorial layout: no broadsheet columns, hairline rules or print styling.
- Not a cream background with a terracotta accent.
- Not a stack of identical cards with the same radius and shadow.
- Not neon on black: dark mode is the same system with the lights down, not a different personality.

## Logo

"One income, three destinations": an income bar that splits into housing, everyday and saved, drawn like the money flow chart. The wordmark is Instrument Sans at width 80 and weight 600, outlined. Files live in `docs/design/logo/` (lockup, symbol and app icon, each in colour, dark and mono, plus `favicon.svg`); in the app use the `Logo` component (`variant="lockup|symbol|icon"`, `tone="colour|mono"`). Keep clear space of half the symbol's height around it and do not recolour the three destinations except in mono.
