// Mirrors the backend JSON. Amounts are integer minor units (GBP unless a field says otherwise).

export interface User { id: number; username: string; member_id: number; member_name: string }
export interface SessionInfo { user: User; csrf_token: string }
export interface Member { id: number; name: string }
export interface Meta { is_demo: boolean; reporting_currency: string; version: string }
export interface Institution { id: number; name: string }
export interface Owner { member_id: number; member_name: string; share_bp: number }
export interface Account {
  id: number; institution_id: number; institution: string; name: string; type: string
  kind: 'asset' | 'liability'; currency: string; status: string; liquid: boolean
  closed_on: string | null; owners: Owner[]
}
export interface Snapshot {
  id: number; account_id: number; as_of: string; amount_minor: number; currency: string; source: string
}
export interface FxRate { id: number; as_of: string; base: string; quote: string; rate: string; source: string }

export interface Kpis {
  net_worth: number; assets: number; liabilities: number; liquid_net_worth: number
  change_vs_previous_month: number | null
  change_vs_12_months_ago?: number | null
}
export interface SeriesPoint { date: string; assets: number; liabilities: number; net_worth: number; estimated?: boolean; partial?: boolean; estimated_bp?: number }
export interface AllocationItem { type: string; kind: 'asset' | 'liability'; amount: number }
export interface ExposureItem { currency: string; amount_gbp: number }
export interface AccountRow {
  account_id: number; name: string; institution: string; type: string; kind: 'asset' | 'liability'
  currency: string; native_balance: number | null; gbp_balance: number | null
  last_as_of: string | null; stale: boolean; sparkline: (number | null)[]; liquid: boolean; estimated_months?: number
  change_minor?: number | null
}
export interface OverviewWarning { code: 'missing_fx' | 'no_snapshot' | 'stale'; account_id: number; detail: string }
export interface Overview {
  is_demo: boolean; view: string; as_of: string; reporting_currency: string; kpis: Kpis
  series: SeriesPoint[]; allocation: AllocationItem[]; liquidity: { liquid: number; illiquid: number }
  currency_exposure: ExposureItem[]; accounts: AccountRow[]; warnings: OverviewWarning[]
  changes_by_type?: { type: string; kind: 'asset' | 'liability'; change_minor: number | null }[]
}

export interface PreviewRow {
  line: number; account_name: string; as_of: string | null; amount_minor: number | null
  currency: string | null; status: 'new' | 'unchanged' | 'conflict' | 'error'; message: string
  account_id: number | null
}
export interface ImportPreview { file_sha256: string; rows: PreviewRow[]; can_commit: boolean }

// ---- Transactions, imports and planning ----
export interface CheckinRow {
  account_id: number; name: string; institution: string; type: string; kind: 'asset' | 'liability'
  currency: string; last_minor: number | null; last_as_of: string | null; last_source: string | null
  recorded_for_date: boolean
}

export interface MortgageTermRow { id: number; effective_from: string; rate: string; payment_minor: number }
export interface OverpaymentRow { id: number; on: string; amount_minor: number; note: string }
export interface ScheduleRow {
  start: string; end: string; opening_minor: number; interest_minor: number; payment_minor: number
  overpayment_minor: number; principal_minor: number; closing_minor: number
}
export interface DriftRow { from_date: string; to_date: string; expected_minor: number; actual_minor: number; difference_minor: number }
export interface MortgageSummary {
  repaid_on: string | null; never_repaid: boolean; total_interest_minor: number; months_left: number | null
  current_rate: string | null; current_payment_minor: number | null; warnings: string[]
}
export interface Mortgage {
  account_id: number; name: string; currency: string; configured: boolean
  payment_day: number | null; basis: 'daily' | 'monthly' | 'month_end' | null
  anchor: { as_of: string; balance_minor: number } | null
  terms: MortgageTermRow[]; overpayments: OverpaymentRow[]
  summary: MortgageSummary | null; schedule?: ScheduleRow[]; drift: DriftRow[]
  overpaid_this_year_minor?: number
  what_if?: { extra_monthly_minor: number; repaid_on: string | null; months_left: number | null; total_interest_minor: number; interest_saved_minor: number; schedule: ScheduleRow[] } | null
}

export interface FlowRecent { period: string; planned_minor: number | null; actual_minor: number | null }
export interface Flow {
  id: number; name: string; direction: 'in' | 'out'; amount_minor: number; currency: string
  frequency: 'monthly' | 'quarterly' | 'annual'; day: number; start_date: string; end_date: string | null
  account_id: number | null; account_name: string | null
  owners: { member_id: number; member_name: string; share_bp: number }[]
  monthly_equivalent_minor: number; recent: FlowRecent[]
}

export interface ForecastPoint { date: string; assets: number; liabilities: number; net_worth: number }
export interface Forecast {
  is_projection: true; reporting_currency: string; months: number; series: ForecastPoint[]
  unallocated_minor: number; assumptions: { account_id: number; name: string; growth: string; from_terms?: boolean }[]
  mortgages: { account_id: number; name: string; repaid_on: string | null }[]
  warnings: string[]; notes: string[]
  low?: ForecastPoint[]; high?: ForecastPoint[] // every growth assumption one point lower / higher
}
export interface GrowthRow { account_id: number; name: string; type: string; growth: string; from_terms?: boolean }
export interface SavingsTermRow { id: number; effective_from: string; rate: string; fixed_until: string | null }
export interface SavingsAccount {
  account_id: number; name: string; type: string; currency: string; terms: SavingsTermRow[]
  current: { effective_from: string; rate: string; fixed_until: string | null; days_left: number | null } | null
  maturing_soon: boolean; balance: { as_of: string; amount_minor: number } | null
  accrued_minor: number; estimated_minor: number | null; is_estimate: boolean
}
// A goal keeps the currency it was made in (goal_*); the rest is weighed in the general currency
// (currency) at today's rate, or null when there is no rate yet (rate_missing).
export interface Goal {
  id: number; name: string; target_date: string; account_id: number | null; account_name: string | null
  goal_currency: string; goal_target_minor: number; currency: string; rate_missing: boolean
  target_minor: number | null; current_minor: number | null; months: number; projected_minor: number | null
  shortfall_minor: number | null; extra_monthly_minor: number | null; required_monthly_minor: number | null; on_track: boolean | null
}

export interface TxRow {
  line: number; status: 'new' | 'duplicate' | 'error'; posted_on: string | null; amount_minor: number | null
  description: string; category: string | null; message: string
}
export interface TxPreview {
  file_sha256: string; profile: string; rows: TxRow[]; counts: { new: number; duplicate: number; error: number }
  can_commit: boolean; file_accounts: { value: string; count: number }[]; needs_account_choice: boolean
  statement?: { period_start: string; period_end: string; start_minor: number; end_minor: number } | null
  warnings?: string[]
  balance_note?: string | null // what happens to the file's balances when not all are recorded; never a warning
}
export interface MortgagePdfPlan {
  lender: string; as_of: string; balance_minor: number; payment_minor: number; rate: string
  configure: { payment_day: number; basis: string } | null
  new_snapshots: { as_of: string; amount_minor: number }[]; matching_snapshots: number
  terms: { effective_from: string; rate: string; payment_minor: number; status: 'new' | 'exists' | 'conflict' }[]
  conflicts: string[]; can_commit: boolean
}
export interface Transaction {
  id: number; account_id: number; posted_on: string; amount_minor: number; currency: string
  description: string; category: string | null; excluded: boolean
  payee?: string; account_name?: string
}
export interface SpendingReport {
  currency: string; months: { month: string; income_minor: number; spending_minor: number; net_minor: number }[]
  categories: { category: string; spending_minor: number }[]
  income_categories: { category: string; income_minor: number }[]
  payees: { payee: string; spending_minor: number; count: number }[]
  sources: { payee: string; income_minor: number; count: number }[]
  average_monthly_spending_minor: number; months_with_data: number; skipped_other_currency: number
  internal_count?: number; internal_minor?: number
  partial_months: string[]
  typical: { months: number; income_minor: number; spending_minor: number; net_minor: number; total_net_minor: number; saving_rate_bp: number | null }
  against_usual?: AgainstUsual
}
export interface AgainstUsual {
  month: string; partial: boolean
  categories: { category: string; spending_minor: number; usual_minor: number | null; vs_usual_minor: number | null }[]
}
export interface CategoryRules {
  rules: { payee: string; category: string; count: number; total_minor: number }[]
}
export interface CategorySuggestions {
  categories: string[]
  payees: { payee: string; direction: 'in' | 'out'; count: number; total_minor: number; suggestion: string | null }[]
}

export interface PlannerTransfer {
  from_account_id: number; from_name: string; to_account_id: number; to_name: string
  amount_minor: number; suggested_minor: number; by: string
}
export interface PlannerAccount {
  account_id: number; name: string; opening_minor: number; opening_as_of: string | null; buffer_minor: number
  currency: string; native_opening_minor: number | null; fx_rate: string | null; fx_as_of: string | null
  lowest_minor: number; lowest_before_minor: number; lowest_on: string | null; need_minor: number
  first_breach: string | null; closing_minor: number
  events: { on: string; label: string; amount_minor: number; kind: 'item' | 'transfer' }[]
  daily?: { on: string; balance_minor: number }[] // end of each day, after the suggested transfers
  daily_before?: { on: string; balance_minor: number }[] // the same days if nothing is moved
}
export interface PlannerItem {
  account_id: number; key: string; direction: 'in' | 'out'; label: string; detected_label: string; amount_minor: number
  detected_amount_minor: number; day: number; months: number; variable: boolean
  source: 'history' | 'flow' | 'card'; ignored: boolean; overridden: boolean
}
export interface CashPlanData {
  as_of: string; start: string; end: string; source_account_id: number | null; shortfall_minor: number
  income_minor: number; outgoings_minor: number; notes: string[]; currency: string // the general currency
  transfers: PlannerTransfer[]; accounts: PlannerAccount[]; items: PlannerItem[]
}

// What Njord would make of a statement that matches no account.
export interface InboxProposal { institution: string; type: string; currency: string; name: string; ref: string | null }
export interface InboxTarget {
  key: string; kind: string; file_account: string | null; account_id: number | null; account_name: string | null
  proposal?: InboxProposal | null; suggested_account_id?: number | null
  matched_by?: 'format' | 'balance' | null // 'format': the account came from where this bank's files went before; 'balance': from the balance it had reached. Neither is from the file or an answer
  possible_account_ids?: number[] // with no account_id and no error: the accounts to ask between
  // every active account, the bank's first, with who owns it and its last four digits
  choices: { id: number; name: string; institution?: string; owners?: number[]; last4?: string | null }[]
  summary: {
    new?: number; duplicate?: number; error?: number; warnings?: string[]; can_commit?: boolean; detail?: string
    period_start?: string; period_end?: string; end_minor?: number; currency?: string; matches?: boolean | null; balances_new?: number
    read_as?: string | null // the bank whose learned columns read this CSV
    balance_note?: string | null // what will happen to the file's balances when not all are recorded; never a question
  }
  error: string | null
  // balances: what the import recorded (undoing it removes them); balance_note: why some were not
  result?: { status: string; added: number; message: string; batch_id?: number | null; balances?: number; balances_recorded?: boolean; balance_note?: string | null }
}
// A CSV Njord cannot read yet: its columns, Njord's guess, and the banks whose columns it shares.
export interface FormatNeeded { header: string[]; mapping: ImportMapping; check: string[]; unplaced: string[]; banks: { id: number; bank: string }[] }
export interface InboxFile { name: string; error: string | null; targets: InboxTarget[]; format_needed?: FormatNeeded | null }
export interface InboxResult { files: InboxFile[] }

// One file's import into an account (GET /accounts/{id}/imports); an undone one stays, with when.
export interface ImportRecord {
  batch_id: number; created_at: string; kind: string; file_name: string | null; accounts: string[]; period_start: string | null; period_end: string | null
  transactions: number; balances: number; undone_at: string | null
  format?: boolean // read through a saved format: its columns can be mapped again after undoing it
}

// ---- Markets ----
export interface Holding {
  account_id: number; account_name: string; ticker: string; kind: 'open_market' | 'rsu'; currency: string; shares: string
  upcoming: { on: string; shares: string; added: string; value_minor: number }[]
  unvested_shares: string; unvested_value_minor: number; unvested_value_reporting_minor: number | null; grant_gain_minor: number | null
  lots: MarketLot[]
  price: string; price_on: string; value_minor: number; value_reporting_minor: number | null
  cost_minor: number | null; cost_reporting_minor: number | null; cost_estimated: boolean
  gain_minor: number | null; gain_reporting_minor: number | null
  series: { date: string; price: string; value_minor: number; value_reporting_minor: number | null }[]
}
export interface MarketLot {
  id: number; on: string; shares: string; vested: boolean; price: string | null
  grant_date: string | null; grant_price: string | null; value_minor: number | null
}
export interface ForeignCash {
  account_id: number; name: string; currency: string; native_minor: number; reporting_minor: number | null
  rate: string | null; since: string; fx_effect_minor: number | null
  series: { date: string; native_minor: number; rate: string | null; reporting_minor: number | null }[]
}
export interface MarketPosition { id: number; account_id: number; account_name: string; ticker: string; kind: 'open_market' | 'rsu'; currency: string; as_of: string; shares: string; price: string | null; grant_date: string | null; grant_price: string | null }
export interface MarketsSummary {
  owned_reporting_minor: number; unvested_reporting_minor: number; foreign_reporting_minor: number; complete: boolean
  owned_by_account: { account_id: number; owned_reporting_minor: number; complete: boolean }[]
}
// Every *_reporting_minor is in reporting_currency, the household's general currency.
export interface MarketsData { as_of: string; reporting_currency: string; summary: MarketsSummary; holdings: Holding[]; foreign: ForeignCash[]; positions: MarketPosition[] }

// ---- Money flow ----
export interface FlowNode {
  id: string; label: string; column: 0 | 1 | 2 | 3; group: 'housing' | 'everyday' | 'saved' | null; value_minor: number
  usual_minor?: number | null // median of the previous six complete months (one-month periods only)
  vs_usual_minor?: number | null // value_minor minus usual_minor, worked out by the backend
  folded?: number // "Other payees (N)": how many payees it folds
}
export interface FlowLink { source: string; target: string; value_minor: number }
export interface FlowReport { start: string; end: string; months: number; currency: string; total_in_minor: number; nodes: FlowNode[]; links: FlowLink[] }
export interface FlowDetail {
  node: FlowNode; start: string; end: string; months: number; currency: string
  total_minor: number; count: number; note: string
  parts: { label: string; value_minor: number }[]
  payees: { payee: string; total_minor: number; count: number }[]
  transactions: { id: number; posted_on: string; account_name: string; description: string; payee?: string; category: string | null; amount_minor: number; share_minor?: number }[]
  truncated: boolean
}
export interface FlowFocus extends FlowReport { node: FlowNode; breadcrumb: { id: string; label: string; value_minor?: number }[]; all_minor?: number }

// Settings > Household and people: a person, their sign-in and what they own.
export interface Person {
  id: number
  name: string
  sign_in: { id: number; username: string } | null
  accounts: number
  flows: number
}

// ---- Any bank's CSV: the columns Njord has been shown ----
export type DateOrder = 'dmy' | 'mdy' | 'ymd'
// Three shapes of amount: one signed column, money in and out, or a value with a direction column.
export type AmountMapping = { signed: string; flip: boolean } | { money_in: string; money_out: string } | { value: string; direction: string; out_words: string[] }
export interface ImportMapping {
  date: string
  date_order: DateOrder
  description: string[]
  amount: AmountMapping
  decimal: '.' | ','
  balance: string | null
  account: string | null
  category: string | null
  currency: string
  balance_owed: boolean
}
export type ColumnRole = 'date' | 'description' | 'money_in' | 'money_out' | 'signed' | 'value' | 'direction' | 'balance' | 'account' | 'category'
export interface FormatPreviewRow {
  line: number
  posted_on: string | null
  description: string
  amount_minor: number | null
  balance_minor: number | null
  error: string | null
}
export interface FormatPreview {
  header: string[]
  mapping: ImportMapping
  columns: { name: string; role: ColumnRole | null }[] // the job each column was given (null: not used)
  check: string[] // fields the guess is not sure of (empty when a mapping was sent)
  unplaced: string[]
  direction_values: string[] // the distinct values of the direction column, when there is one
  raw_rows: string[][] // the first 5 data rows' cells as the file has them, aligned with `header`
  rows: FormatPreviewRow[] // the first 20
  row_count: number
  errors: number
  balance_check: { state: 'ok' | 'bad' | 'none'; checked: number; bad: number; bad_lines: number[] }
  dates?: { both_ways: boolean; first: string | null; last: string | null; other_first: string | null; other_last: string | null } | null
}
export interface ImportFormat {
  id: number
  bank: string
  header: string[]
  mapping: ImportMapping
  created_at: string
}
// Settings > Import formats: a bank Njord has learned, and the files it has read.
export interface LearnedFormat {
  id: number
  bank: string
  header: string[]
  created_at: string
  used: { files: number; accounts: string[] }
}
