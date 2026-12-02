# ADR 0009: Corriente design system

Status: accepted (2026-12-01)

## Context
The first dashboard used a generic palette and type that looked like many other generated finance UIs. Njord is going to be open-sourced for any household and any country, so it needs a visual identity of its own and rules that contributors and coding agents can follow without asking. Several directions were explored; the owner chose Corriente. The dashboard also lacked a designed money flow view, which is the thing that best explains a month.

## Decision
- Adopt Corriente, documented in `docs/design/corriente.md`.
- Colour stays in `src/lib/palette.ts` as the single source, applied as CSS variables by `theme.tsx` and checked for contrast by `palette.test.ts`. Other tokens (type, space, radius, shadow, motion, layout, flow chart) live in `src/design-tokens.ts` and the `@theme` block of `index.css`.
- One typeface for the whole app, chosen by the `--font-brand` token: Instrument Sans by default (figures narrowed through its width axis), Source Serif 4 as the tokenised alternative. The two are never mixed. Both are self-hosted through Fontsource; no font CDN.
- Household members get a list of eight colours by index, not named slots.
- The money flow chart (`FlowChart.tsx`) is specified and tokenised as the Overview centrepiece.

## Consequences
- Components must not hard-code colours or radii; new tokens go through `palette.ts` or `design-tokens.ts` first.
- Two small, OFL-licensed font packages are added to the dashboard.
- `components/spending/colours.ts` and `charts/common.tsx` still hold older chart colours and a 6px tooltip radius; move them onto the tokens when those charts are next touched.
