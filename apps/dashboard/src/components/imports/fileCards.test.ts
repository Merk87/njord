import { describe, expect, it } from 'vitest'
import type { InboxFile, InboxTarget } from '../../types'
import { readyByDefault } from '../../pages/inbox/useStatements'
import { cardsOf, tally } from './fileCards'

const summary = { new: 5, duplicate: 0, warnings: [], can_commit: true }
const target = (extra: Partial<InboxTarget> = {}): InboxTarget => ({ key: 'k', kind: 'Northbank CSV', file_account: null, account_id: 1, account_name: 'Joint Bills', choices: [], summary, error: null, ...extra })
const file = (name: string, extra: Partial<InboxFile> = {}): InboxFile => ({ name, error: null, targets: [target()], ...extra })
const mapping = { date: 'Date', date_order: 'dmy' as const, description: ['D'], amount: { signed: 'A', flip: false }, decimal: '.' as const, balance: null, account: null, category: null, currency: 'GBP', balance_owed: false }
const needed = (banks: { id: number; bank: string }[]) => ({ header: ['Date'], mapping, check: [], unplaced: [], banks })
const states = (files: InboxFile[], picked: string[] = [], undone: number[] = []) => cardsOf(files, picked, undone).map((c) => c.state)

describe('which state a file card is in', () => {
  it('reads each file by what the server found', () => {
    expect(
      states([
        file('a.csv'),
        file('b.pdf', { targets: [target({ account_id: null, account_name: null, proposal: { institution: 'Northbank', type: 'current', currency: 'GBP', name: 'Northbank ••5678', ref: null } })] }),
        file('c.pdf', { targets: [target({ account_id: null, account_name: null })] }),
        file('d.csv', { targets: [], format_needed: needed([]) }),
        file('e.csv', { targets: [], format_needed: needed([{ id: 1, bank: 'Harbour' }, { id: 2, bank: 'Kite' }]) }),
        file('f.pdf', { error: 'not a statement', targets: [] }),
        file('g.pdf', { targets: [target({ summary: { ...summary, new: 0, duplicate: 4 } })] }),
        file('h.csv', { targets: [target({ summary: { ...summary, warnings: ['looks like a copy'] } })] }),
      ]),
    ).toEqual(['ready', 'new-account', 'pick-account', 'unknown-csv', 'which-bank', 'left-out', 'left-out', 'review'])
  })

  it('a part that could be more than one account asks whose it is', () => {
    const open = (extra: Partial<InboxTarget>) => file('a.pdf', { targets: [target({ account_id: null, account_name: null, ...extra })] })
    const proposal = { institution: 'Revolut', type: 'current', currency: 'GBP', name: 'Revolut GBP', ref: null }
    const asks = open({ possible_account_ids: [4, 5], proposal })
    expect(states([asks])).toEqual(['whose'])
    expect(tally(cardsOf([asks], [], []))).toEqual({ ready: 0, needYou: 1, leftOut: 0 })
    for (const ids of [[], undefined]) {
      expect(states([open({ possible_account_ids: ids, proposal }), open({ possible_account_ids: ids })])).toEqual(['new-account', 'pick-account'])
    }
    expect(states([open({ possible_account_ids: [4, 5], proposal, error: 'Two files here are called the same.' })])).toEqual(['left-out'])
  })

  it('a warned file is ready once the person waves it through', () => {
    const warned = file('h.csv', { targets: [target({ summary: { ...summary, warnings: ['looks like a copy'] } })] })
    expect(states([warned], ['h.csv'])).toEqual(['ready'])
  })

  it('after an import a card is imported, or undone when its batch was undone', () => {
    const done = (batch: number | null) => file('a.pdf', { targets: [target({ result: { status: 'imported', added: 9, message: '', batch_id: batch } })] })
    expect(states([done(4)])).toEqual(['imported'])
    expect(states([done(4)], [], [4])).toEqual(['undone'])
    expect(states([file('b.pdf', { targets: [target({ result: { status: 'nothing new', added: 0, message: '' } })] })])).toEqual(['left-out'])
  })

  it('counts what is ready, what needs the person and what is left out; left out never needs them', () => {
    const cards = cardsOf([file('a.csv'), file('d.csv', { targets: [], format_needed: needed([]) }), file('f.pdf', { error: 'x', targets: [] })], [], [])
    expect(tally(cards)).toEqual({ ready: 1, needYou: 1, leftOut: 1 })
  })

  it('a file with two accounts has two cards, and an error leaves one', () => {
    expect(cardsOf([file('a.pdf', { targets: [target({ key: '1' }), target({ key: '2' })] })], [], []).map((c) => c.entry.first)).toEqual([true, false])
    expect(cardsOf([file('a.pdf', { error: 'x', targets: [target()] })], [], [])).toHaveLength(1)
  })

  it('a file is committed when something in it is ready and nothing needs an answer', () => {
    const nothingNew = target({ key: 'n', summary: { ...summary, new: 0, duplicate: 3 } })
    const unassigned = target({ key: 'u', account_id: null, account_name: null })
    const warned = target({ key: 'w', summary: { ...summary, warnings: ['looks like a copy'] } })
    const broken = target({ key: 'b', error: 'could not read this account' })
    expect(readyByDefault(file('a.pdf', { targets: [target(), nothingNew] }))).toBe(true)
    expect(readyByDefault(file('a.pdf', { targets: [target(), broken] }))).toBe(true)
    expect(readyByDefault(file('a.pdf', { targets: [target(), unassigned] }))).toBe(false)
    expect(readyByDefault(file('a.pdf', { targets: [target(), warned] }))).toBe(false)
    expect(readyByDefault(file('a.pdf', { targets: [nothingNew, broken] }))).toBe(false)
    expect(readyByDefault(file('a.pdf', { targets: [] }))).toBe(false)
    // The cards say the same: ready and left out, so nothing waits on the person.
    expect(states([file('a.pdf', { targets: [target(), nothingNew] })])).toEqual(['ready', 'left-out'])
  })
})
