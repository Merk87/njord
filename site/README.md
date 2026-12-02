# Njord landing page

The public page for Njord, published to GitHub Pages by a workflow whenever `site/` changes on `main`.

Plain HTML, CSS and a little JavaScript: no build step, no dependencies, and no third-party requests (fonts are self-hosted, like the app).

- `index.html`: the page. UK English, sentence case, synthetic figures only.
- `styles.css`: Corriente tokens copied from `apps/dashboard/src/lib/palette.ts`. Keep them in step.
- `flow.js`: the money flow chart (same anatomy as the app's `FlowSankey`), the theme switch and the copy button.
- `theme.js`: picks light or dark before first paint.
- `assets/fonts`: Instrument Sans and Source Serif 4 (SIL OFL 1.1, licences alongside).
- `assets/screens`: thumbnails of the redesign mock-ups.

Preview locally: `python3 -m http.server -d site 8000`, then open http://localhost:8000.

Publishing: `.github/workflows/pages.yml` deploys `site/`, with the demo under `demo/`, to GitHub Pages (Pages source: "GitHub Actions"): on pushes to `main` that touch `site/`, `apps/` or `scripts/`, every Monday, and by hand from the Actions tab with "Run workflow". It runs the backend and dashboard tests first; if anything fails, nothing is deployed and the last good site stays live.

## The demo

`demo/` is the real dashboard showing a made-up household, read-only. `scripts/build_demo.sh` builds it:

1. `scripts/demo_backend.py` serves the API on this machine from a new temporary database filled by `seed-demo` (never `data/`, never the network).
2. A crawl (`apps/dashboard/demo/crawl.demo.tsx`) renders every page a visitor can reach, following links and the Money flow chart, and saves each answer under a hash of its request.
3. The dashboard is built in demo mode (`vite build --mode demo`): it reads those answers instead of the API, freezes "today" at the day they were recorded, refuses every change ("This is a demo: nothing is saved.") and shows a demo banner.

Preview both pages as GitHub serves them: `scripts/demo.sh`, then open http://127.0.0.1:8096/njord/ and http://127.0.0.1:8096/njord/demo/. Anything the demo was never asked during the crawl says "Not part of the demo" and is logged in the browser console as `[njord demo] not recorded:`.
