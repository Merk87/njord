# ADR 0002: Money as integer minor units

Status: accepted

## Context
Financial amounts must never use binary floating point. SQLite has no decimal type, and SQLAlchemy's `Numeric` on SQLite is float-backed (it warns about this), so a "decimal" column would silently reintroduce floats.

## Decision
- Store amounts as integers in minor units, with an ISO 4217 currency code. The minor-unit exponent comes from the currency (GBP and USD 2, JPY 0).
- Store FX rates as scaled integers (for example, rate × 10^8) or decimal strings, together with date, base, quote and source.
- Arithmetic uses Python `int` and, where division is needed, `decimal.Decimal` with explicit rounding at defined points.
- Preserve original currency and amount, account currency, reporting currency, the rate used and its source.
- A test fails if a `float` enters a monetary code path.

## Consequences
- Exact, auditable sums that behave the same on SQLite and a future PostgreSQL.
- Display formatting is the frontend's only job.
- Currency exponent edge cases (zero-decimal currencies, crypto) need explicit handling when added.
