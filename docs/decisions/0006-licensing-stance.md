# ADR 0006: Licensing stance

Status: accepted (2026-11-29), amended 2026-12-01 (`-only`). Supersedes the initial MIT licence from the repository's first commit. This is not legal advice.

## Context
The repository started with an MIT `LICENSE`. The maintainer moved to a copyleft licence that fits a self-hosted financial application and wanted an open source licence that is as restrictive as open source allows. Several candidate engines are AGPL-3.0 (Firefly III, Wealthfolio, Ghostfolio, Sure). Beancount and hledger are GPL. Actual Budget and Fava are MIT.

## Decision
- Njord is licensed under **AGPL-3.0-only**. The `LICENSE` file is the unmodified official text (checked byte for byte against https://www.gnu.org/licenses/agpl-3.0.txt on 2026-12-01, SHA-256 `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`).
- **Why the strongest OSI-approved licence.** AGPL adds network copyleft (section 13) to the GPL: anyone who modifies Njord and lets others use it over a network must offer them the modified source. Nothing stronger is still "open source" in the OSI sense. Source-available licences with non-commercial or competition limits (PolyForm Noncommercial, BSL, Commons Clause) are not open source and were not chosen.
- **Why `-only` rather than `-or-later`.** `-or-later` lets recipients opt into any future FSF version of the AGPL. `-only` pins the terms to version 3, so a future licence text we have not read cannot be applied to this code. The check: every runtime dependency (see `THIRD_PARTY_NOTICES.md`) is MIT, BSD, ISC, Apache-2.0, MIT-0, PSF or a dual of those, all compatible with AGPL-3.0 (Apache-2.0 is compatible with version 3, not version 2). Nothing is GPL-2.0-only. So `-only` costs no dependency.
- **Cost of `-only`.** (1) If the FSF ever publishes AGPL version 4, relicensing to it needs the consent of every copyright holder (today there is one; each outside contribution adds one). (2) Code we may want to copy from a project licensed `GPL-2.0-only` is not usable under either choice; code licensed AGPL-3.0-or-later or GPL-3.0-or-later is usable under `-only`. (3) Recipients lose the option to follow later versions; this is the intended restriction.
- The maintainer is the sole copyright holder to date, so relicensing needed no one else's consent. Copies already obtained under MIT stay MIT. Contributions are accepted only under AGPL-3.0-only (see `CONTRIBUTING.md`).
- Runtime and build dependencies must be compatible with AGPL-3.0: MIT, BSD, ISC, Apache-2.0, MPL-2.0, LGPL, GPL-3.0 and AGPL-3.0 are fine. **GPL-2.0-only is not compatible.** Check a dependency's exact licence when adding it and update `THIRD_PARTY_NOTICES.md`.
- The AGPL network clause applies when someone else interacts with a modified version over a network. Private use by a household creates no obligation to publish.
- The licence is declared once, repository-wide (`LICENSE`, `apps/core/pyproject.toml`, `apps/dashboard/package.json`, README), not as a header in every source file.

## Alternatives that are not open source (for the maintainer to weigh; not adopted)
- **PolyForm Noncommercial 1.0.0:** anyone may read, run and modify for non-commercial purposes only; commercial use needs a separate deal. Not OSI open source.
- **Business Source License 1.1:** source available, production use limited until a change date, then converts to an open licence. Not OSI open source.
- **Commons Clause on top of another licence:** adds a ban on selling the software. Not OSI open source and legally awkward to apply.
- **Dual licensing (AGPL plus a paid commercial licence):** stays open source and gives a route for commercial users who cannot accept AGPL; needs a contributor licence agreement so the maintainer can relicense contributions.

## Consequences
- Adding a dependency that is GPL-2.0-only, proprietary or otherwise incompatible requires an ADR.
- Enable Banking's free tier is for personal use only. That is a provider term, not a licence matter.
