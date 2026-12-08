import { describe, expect, it } from 'vitest'
import { peekRows } from './csvPeek'

const header = ['Date', 'Description', 'Amount']

describe('peekRows', () => {
  it('returns the first rows after the header, with quoted cells and commas inside them', () => {
    const text = 'Date,Description,Amount\n01/06/2026,"SHOP, THE ""BEST""",-4.20\n02/06/2026,CAFE,-3.00\n03/06/2026,A,1\n'
    expect(peekRows(text, header, 2)).toEqual([['01/06/2026', 'SHOP, THE "BEST"', '-4.20'], ['02/06/2026', 'CAFE', '-3.00']])
  })

  it('skips a preamble, a byte order mark and other delimiters', () => {
    const text = '﻿Statement for Alex\r\n\r\nDate;Description;Amount\r\n01/06/2026;CAFE;-3,00\r\n'
    expect(peekRows(text, header)).toEqual([['01/06/2026', 'CAFE', '-3,00']])
  })

  it('shows nothing when the header is not in the text', () => {
    expect(peekRows('a,b\n1,2\n', header)).toEqual([])
  })
})
