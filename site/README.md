# Njord landing page

The public page for Njord, published to GitHub Pages by a workflow whenever `site/` changes on `main`.

Plain HTML, CSS and a little JavaScript: no build step, no dependencies, and no third-party requests (fonts are self-hosted, like the app).

- `index.html`: the page. UK English, sentence case, synthetic figures only.
- `styles.css`: Corriente tokens copied from `apps/dashboard/src/lib/palette.ts`. Keep them in step.
- `flow.js`: the money flow chart (same anatomy as the app's `FlowChart`), the theme switch and the copy button.
- `theme.js`: picks light or dark before first paint.
- `assets/fonts`: Instrument Sans and Source Serif 4 (SIL OFL 1.1, licences alongside).
- `assets/screens`: thumbnails of the redesign mock-ups.

Preview locally: `python3 -m http.server -d site 8000`, then open http://localhost:8000.

One-off setup:

1. Move `site/deploy/pages.yml` to `.github/workflows/pages.yml` and push it (the workflow file has to be pushed by you: automated tools cannot add workflows).
2. In the repository settings, under Pages, set Source to "GitHub Actions".
