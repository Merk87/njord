import type { Account, Member, Meta, Overview } from './types'

// Same hand-computed household as apps/core/tests/test_reporting.py (figures are GBP minor units).
export const overviewFixture: Overview = {
  is_demo: false,
  view: 'household',
  as_of: '2026-02-28',
  reporting_currency: 'GBP',
  kpis: {
    net_worth: 11_410_101,
    assets: 31_350_101,
    liabilities: 19_940_000,
    liquid_net_worth: 1_310_101,
    change_vs_previous_month: 230_101,
  },
  series: [
    { date: '2026-01-31', assets: 31_180_000, liabilities: 20_000_000, net_worth: 11_180_000 },
    { date: '2026-02-28', assets: 31_350_101, liabilities: 19_940_000, net_worth: 11_410_101 },
  ],
  allocation: [
    { type: 'property', kind: 'asset', amount: 30_000_000 },
    { type: 'savings', kind: 'asset', amount: 1_000_101 },
    { type: 'current', kind: 'asset', amount: 200_000 },
    { type: 'investment', kind: 'asset', amount: 150_000 },
    { type: 'mortgage', kind: 'liability', amount: 19_900_000 },
    { type: 'credit_card', kind: 'liability', amount: 40_000 },
  ],
  liquidity: { liquid: 1_310_101, illiquid: 10_100_000 },
  currency_exposure: [
    { currency: 'GBP', amount_gbp: 11_260_101 },
    { currency: 'USD', amount_gbp: 150_000 },
  ],
  accounts: [
    {
      account_id: 1, name: 'Joint Savings', institution: 'Bank', type: 'savings', kind: 'asset',
      currency: 'GBP', native_balance: 1_000_101, gbp_balance: 1_000_101, last_as_of: '2026-02-28',
      stale: false, sparkline: [1_000_000, 1_000_101], liquid: true,
    },
    {
      account_id: 2, name: 'Sam USD', institution: 'Bank', type: 'investment', kind: 'asset',
      currency: 'USD', native_balance: 200_000, gbp_balance: 150_000, last_as_of: '2026-02-28',
      stale: false, sparkline: [80_000, 150_000], liquid: true,
    },
    {
      account_id: 3, name: 'House', institution: 'Bank', type: 'property', kind: 'asset',
      currency: 'GBP', native_balance: 30_000_000, gbp_balance: 30_000_000, last_as_of: '2025-12-01',
      stale: true, sparkline: [30_000_000, 30_000_000], liquid: false,
    },
    {
      account_id: 4, name: 'Euro Pot', institution: 'Bank', type: 'savings', kind: 'asset',
      currency: 'EUR', native_balance: 500_000, gbp_balance: null, last_as_of: '2026-01-31',
      stale: false, sparkline: [null, null], liquid: true,
    },
  ],
  warnings: [
    { code: 'stale', account_id: 3, detail: 'Last updated 2025-12-01' },
    { code: 'missing_fx', account_id: 4, detail: 'No EUR/GBP rate on or before 2026-02-28' },
  ],
}

export const membersFixture: Member[] = [
  { id: 1, name: 'Alex' },
  { id: 2, name: 'Sam' },
]
export const metaFixture: Meta = { is_demo: false, reporting_currency: 'GBP', version: '0.1.0' }
export const accountsFixture: Account[] = []
