# Third-party notices

Njord is licensed under AGPL-3.0-only (see `LICENSE`). It depends on the open source packages below, each used under its own licence. All are compatible with AGPL-3.0; none is GPL-2.0-only. This list covers runtime dependencies as resolved on 2026-12-01 (`apps/core/pyproject.toml` and `apps/dashboard/pnpm-lock.yaml` are authoritative). Development tools (pytest, ruff, vitest, vite, typescript and others) are not distributed with Njord and are not listed. To regenerate, inspect the installed package metadata in the backend environment and run `pnpm licenses list --prod` in `apps/dashboard`.

## Backend (Python)

| Package | Licence |
|---|---|
| fastapi, starlette | MIT, BSD-3-Clause |
| uvicorn, click, h11, idna | BSD-3-Clause, MIT |
| sqlalchemy, alembic, mako | MIT |
| markupsafe, python-dotenv, pycparser | BSD-3-Clause |
| pydantic, pydantic-core, pydantic-settings, annotated-types, annotated-doc, typing-inspection | MIT |
| typing-extensions | PSF-2.0 |
| anyio | MIT |
| argon2-cffi, argon2-cffi-bindings | MIT |
| cffi | MIT-0 |
| cryptography | Apache-2.0 OR BSD-3-Clause |
| python-multipart | Apache-2.0 |
| pdfminer.six, charset-normalizer | MIT |
| opentelemetry-api | Apache-2.0 |

## Frontend (JavaScript, bundled into the dashboard)

| Package | Licence |
|---|---|
| react, react-dom, react-is, scheduler | MIT |
| react-router, react-router-dom, cookie, set-cookie-parser | MIT |
| recharts, victory-vendor | MIT (victory-vendor bundles MIT, ISC and BSD-3-Clause code) |
| d3-array, d3-color, d3-format, d3-interpolate, d3-path, d3-scale, d3-shape, d3-time, d3-time-format, d3-timer, internmap | ISC |
| d3-ease | BSD-3-Clause |
| @reduxjs/toolkit, redux, redux-thunk, react-redux, reselect, immer, @standard-schema/* | MIT |
| clsx, decimal.js-light, es-toolkit, eventemitter3, tiny-invariant, use-sync-external-store | MIT |
| @fontsource-variable/instrument-sans (the Instrument Sans typeface, served by Njord itself) | OFL-1.1 (font files shipped alongside the code, not combined with it) |

## Services contacted at run time

These are not dependencies and no code from them is included. See the README for what is sent.
- Frankfurter (api.frankfurter.dev), which republishes European Central Bank reference rates.
- Yahoo Finance's unofficial chart endpoint (query1.finance.yahoo.com), used only for daily share prices. It is not an official API and its terms may not permit every use; you are responsible for complying with them.
