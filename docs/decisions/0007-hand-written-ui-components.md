# ADR 0007: Hand-written UI components instead of the shadcn/ui CLI

Status: accepted (ruling made during MVP implementation, 2026-11-29)

## Context
The approved plan named shadcn/ui. Its CLI is interactive and copies component source into the repo. The MVP needs only a handful of components (button, card, badge, input, select, label).

## Decision
Write those components by hand with Tailwind in `apps/dashboard/src/components/ui/`, in the same copy-in style. Colours come from one palette (`src/lib/palette.ts`) that is applied as CSS variables and checked for WCAG AA contrast by `palette.test.ts`.

## Consequences
- No extra dependency or generated code to review.
- If richer components (dialogs, comboboxes, date pickers) are needed later, adopt shadcn/ui components one at a time at that point.
