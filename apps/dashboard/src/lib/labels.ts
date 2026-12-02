export const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  current: 'Current accounts',
  savings: 'Savings',
  cash_isa: 'Cash ISAs',
  stocks_isa: 'Stocks & Shares ISAs',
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
