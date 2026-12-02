export const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  current: 'Current accounts',
  savings: 'Savings',
  cash_isa: 'Cash ISAs',
  stocks_isa: 'Stocks and shares ISAs',
  investment: 'Investments',
  pension: 'Pensions',
  property: 'Property',
  other_asset: 'Other assets',
  credit_card: 'Credit cards',
  mortgage: 'Mortgages',
  loan: 'Loans',
  other_liability: 'Other liabilities',
}

export const typeLabel = (type: string) => ACCOUNT_TYPE_LABELS[type] ?? type

// One account of each type, for the add-account form (the list above names groups of them).
export const ACCOUNT_TYPES: [string, string][] = [
  ['current', 'Current account'], ['savings', 'Savings account'], ['cash_isa', 'Cash ISA'],
  ['stocks_isa', 'Stocks and shares ISA'], ['investment', 'Investment account'], ['pension', 'Pension'],
  ['property', 'Property'], ['other_asset', 'Other asset'], ['credit_card', 'Credit card'],
  ['mortgage', 'Mortgage'], ['loan', 'Loan'], ['other_liability', 'Other liability'],
]
