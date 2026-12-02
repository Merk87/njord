# ADR 0003: Ownership as per-account shares

Status: accepted (owner, 2026-11-29)

## Context
A household of one or more people needs individual, joint and household views, and joint assets must never be counted twice. (Written for two people; the model has never limited the number, and since December 2026 people are added from the app.)

## Decision
- Ownership is stored on the account or asset as `account_owner(account, member, share_bp)`, in basis points. Shares per account sum to 10,000.
- Joint accounts default to 5,000 / 5,000 and can be overridden (for example, a mortgaged property held 60/40).
- Household view counts each account once at full value. Individual (member) views use balance × share, split by largest remainder so the parts sum exactly. The Joint view shows accounts with more than one owner at full value.
- Identities: member views sum to the Household view; sole-owner accounts of each member plus the Joint view also sum to the Household view. The member views and the Joint view overlap on joint accounts, so they must never be added together.
- No per-transaction splits.
- ISAs are single-owner. Per-person tax-year allowance tracking is Phase 4.

## Alternatives rejected
- Fixed 50/50 only: wrong for unequal holdings.
- Per-transaction splits: flexible but a major source of double counting and review work.

## Consequences
- Double counting is prevented structurally, because views derive from account-level balances.
- The legal ownership of joint accounts may differ from the stored share (for example, joint tenants). The shares are a household-management convention, not a legal statement.
