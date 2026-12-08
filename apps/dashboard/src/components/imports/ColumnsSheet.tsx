import clsx from 'clsx'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, errorText } from '../../api/client'
import { CURRENCIES } from '../../lib/money'
import type { AmountMapping, ColumnRole, DateOrder, FormatPreview, ImportFormat, ImportMapping } from '../../types'
import { Button, ErrorText, Input, Modal, SegmentedControl, Select } from '../ui'
import { FileTable, Proof, ReadingTable } from './ColumnsPreview'
import { CHECKS, ColumnSelect, FieldRow, IN_WORD, LABEL, listed, orderText, reshape, shapeOf, span, Warn, type Row, type Shape } from './ColumnsFields'

const WAIT = 300 // ms of quiet before asking for the reading again

// "Show Njord the columns": for a bank's CSV Njord does not know yet. Njord's guess of which column
// is which is filled in; the person checks it against the file and the rows as Njord reads them,
// names the bank and saves. Nothing is saved until Save and continue.
export function ColumnsSheet({ file, onSaved, onClose }: { file: File; onSaved: (format: ImportFormat) => void; onClose: () => void }) {
  const uid = useId()
  const [preview, setPreview] = useState<FormatPreview | null>(null)
  const [mapping, setMapping] = useState<ImportMapping | null>(null)
  const [unsure, setUnsure] = useState<string[]>([]) // fields Njord was unsure of, until the person changes them
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [bank, setBank] = useState('')
  const [bankError, setBankError] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const latest = useRef(0) // an answer to anything but the latest question is ignored
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const header = preview?.header ?? []

  async function look(send: ImportMapping | null) {
    const asked = ++latest.current
    setLoading(true)
    setLoadError(null)
    try {
      const got = send ? await api.upload<FormatPreview>('/imports/formats/preview', file, { mapping: JSON.stringify(send) }) : await api.upload<FormatPreview>('/imports/formats/preview', file)
      if (asked !== latest.current) return
      setPreview(got)
      if (!send) {
        setMapping(got.mapping)
        setUnsure(got.check)
      }
    } catch (e) {
      if (asked === latest.current) setLoadError(errorText(e))
    } finally {
      if (asked === latest.current) setLoading(false)
    }
  }

  useEffect(() => {
    void look(null)
    return () => {
      latest.current++
      if (timer.current) clearTimeout(timer.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file])

  // A change asks for the reading again once the person pauses; anything still on its way is no longer wanted.
  function change(next: ImportMapping, touched: Row[]) {
    setMapping(next)
    setUnsure((u) => u.filter((f) => !touched.some((r) => (CHECKS[r] as readonly string[]).includes(f))))
    setSaveError(null)
    latest.current++
    setLoading(true)
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => void look(next), WAIT)
  }

  async function save() {
    if (!mapping) return
    setSaving(true)
    setBankError(null)
    setSaveError(null)
    try {
      onSaved(await api.upload<ImportFormat>('/imports/formats', file, { mapping: JSON.stringify(mapping), bank: bank.trim() }))
    } catch (e) {
      // A bank Njord already knows is about the bank's name; anything else is about the columns.
      if (e instanceof ApiError && e.status === 409) setBankError(e.message)
      else setSaveError(errorText(e))
      setSaving(false)
    }
  }

  const id = (name: string) => `${uid}-${name}`
  const marked = (row: Row) => (CHECKS[row] as readonly string[]).some((f) => unsure.includes(f))
  const bankName = bank.trim()
  // A reading that failed to refresh is out of date: it must not be saved as if it were current.
  const outOfDate = loadError !== null && preview !== null
  const settled = mapping !== null && preview !== null && !loading && !outOfDate
  const subtitle = unsure.length === 0 ? 'Njord has a guess. Check it against the first rows, then save.' : unsure.length === 1 ? 'Njord has a guess. One part needs you.' : 'Njord has a guess. Some parts need you.'
  const warnRoles: ColumnRole[] = marked('direction') ? ['direction'] : []

  let form: ReactNode = null
  let reading: ReactNode = null
  if (mapping && preview) {
    const a = mapping.amount
    const shape = shapeOf(a)
    const dates = preview.dates
    const eitherWay = Boolean(dates?.both_ways && dates.first && dates.last && dates.other_first && dates.other_last)
    const words = 'direction' in a ? preview.direction_values : []
    const suggest = preview.balance_check.state === 'bad' && 'out_words' in a ? words.filter((w) => !a.out_words.includes(w) && !IN_WORD.test(w)) : []
    const setAmount = (next: AmountMapping, touched: Row[] = ['amount']) => change({ ...mapping, amount: next }, touched)
    const countOut = (w: string) => 'out_words' in a && setAmount({ ...a, out_words: [...a.out_words, w] }, ['amount', 'direction'])
    const currencies = CURRENCIES.includes(mapping.currency) ? CURRENCIES : [mapping.currency, ...CURRENCIES]
    const orders: DateOrder[] = mapping.date_order === 'ymd' ? ['dmy', 'mdy', 'ymd'] : ['dmy', 'mdy']
    const description = mapping.description
    const setDescription = (next: string[]) => change({ ...mapping, description: next }, ['description'])
    const unplaced = preview.unplaced

    form = (
      <>
        <div>
          <p className="text-sm font-semibold text-ink">Which column is which</p>
          <p className="mb-3 text-small text-muted">Filled in from Njord’s guess</p>
          <div className="space-y-4">
            <FieldRow id={id('date')} label="Date" warn={marked('date')} hint={eitherWay ? undefined : `${orderText[mapping.date_order]}: some dates go past the 12th.`}>
              {(d, ring) => <ColumnSelect id={id('date')} value={mapping.date} header={header} describedBy={d} className={ring} onChange={(v) => change({ ...mapping, date: v ?? '' }, ['date'])} />}
            </FieldRow>
            {eitherWay && dates?.first && dates.last && dates.other_first && dates.other_last && (
              <div className="rounded-control bg-surface-2 p-3">
                <p className="mb-2 text-sm font-semibold text-ink">Every date here could be either way</p>
                <SegmentedControl<DateOrder> label="Date order" options={orders.map((o) => ({ value: o, label: orderText[o] }))} value={mapping.date_order} onChange={(o) => change({ ...mapping, date_order: o }, ['date'])} />
                <p className="mt-2 text-small text-muted">
                  {span(dates.first, dates.last)} reads as {span(dates.other_first, dates.other_last)} the other way.
                </p>
              </div>
            )}
            <FieldRow
              id={id('description')}
              label="Description"
              warn={marked('description')}
              hint={unplaced.length > 0 ? `${listed(unplaced)} ${unplaced.length === 1 ? 'is not used. Add it' : 'are not used. Add one'} if it helps you recognise payments.` : undefined}
            >
              {(d, ring) => (
                <div className="space-y-2">
                  {description.map((col, i) => (
                    <div key={i} className="flex items-center gap-2">
                      <ColumnSelect
                        id={i === 0 ? id('description') : undefined}
                        label={i === 0 ? undefined : `Description, column ${i + 1}`}
                        value={col}
                        header={header}
                        describedBy={i === 0 ? d : undefined}
                        className={ring}
                        onChange={(v) => setDescription(description.map((c, j) => (j === i ? (v ?? '') : c)))}
                      />
                      {i > 0 && (
                        <Button type="button" variant="ghost" aria-label={`Remove column ${i + 1} of the description`} onClick={() => setDescription(description.filter((_, j) => j !== i))}>
                          Remove
                        </Button>
                      )}
                    </div>
                  ))}
                  {description.length < header.length && (
                    <button
                      type="button"
                      onClick={() => setDescription([...description, header.find((h) => !description.includes(h) && h !== mapping.date) ?? header[0]])}
                      className="rounded-full border border-dashed border-line px-3 py-1 text-sm text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent"
                    >
                      + Add a column
                    </button>
                  )}
                </div>
              )}
            </FieldRow>
          </div>
        </div>

        <div className="space-y-4 border-t border-line pt-4">
          <div className={clsx('grid gap-1 medium:gap-3', LABEL)}>
            <p className="pt-1.5 text-sm text-ink">Amount</p>
            <div>
              <SegmentedControl<Shape>
                label="How the amount is given"
                className="flex-wrap"
                options={[
                  { value: 'signed', label: 'One column' },
                  { value: 'inout', label: 'Money in and out' },
                  { value: 'direction', label: 'Amount and direction' },
                ]}
                value={shape}
                onChange={(s) => s !== shape && setAmount(reshape(s, mapping, header, preview.direction_values))}
              />
              {marked('amount') && <Warn id={id('amount-check')} />}
            </div>
          </div>
          {'signed' in a && (
            <>
              <FieldRow id={id('amount')} label="Amount">
                {(d) => <ColumnSelect id={id('amount')} value={a.signed} header={header} describedBy={d} onChange={(v) => setAmount({ ...a, signed: v ?? '' })} />}
              </FieldRow>
              <label className="flex items-center gap-2 text-sm text-ink medium:pl-[7.25rem]">
                <input type="checkbox" checked={a.flip} onChange={(e) => setAmount({ ...a, flip: e.target.checked })} className="size-4 accent-accent" />
                Money out is shown as a positive number
              </label>
            </>
          )}
          {'money_in' in a && (
            <>
              <FieldRow id={id('money-in')} label="Money in">
                {(d) => <ColumnSelect id={id('money-in')} value={a.money_in} header={header} describedBy={d} onChange={(v) => setAmount({ ...a, money_in: v ?? '' })} />}
              </FieldRow>
              <FieldRow id={id('money-out')} label="Money out">
                {(d) => <ColumnSelect id={id('money-out')} value={a.money_out} header={header} describedBy={d} onChange={(v) => setAmount({ ...a, money_out: v ?? '' })} />}
              </FieldRow>
            </>
          )}
          {'direction' in a && (
            <>
              <FieldRow id={id('value')} label="Amount">
                {(d) => <ColumnSelect id={id('value')} value={a.value} header={header} describedBy={d} onChange={(v) => setAmount({ ...a, value: v ?? '' })} />}
              </FieldRow>
              <FieldRow id={id('direction')} label="Direction" warn={marked('direction')} warnText="Check this: which words mean money out">
                {(d, ring) => <ColumnSelect id={id('direction')} value={a.direction} header={header} describedBy={d} className={ring} onChange={(v) => setAmount({ ...a, direction: v ?? '' }, ['amount', 'direction'])} />}
              </FieldRow>
              <div className={clsx('grid gap-1 medium:gap-3', LABEL)}>
                <p id={id('out')} className="pt-1.5 text-sm text-ink">
                  Money out when
                </p>
                <div>
                  <ul aria-labelledby={id('out')} className="flex flex-wrap gap-2">
                    {a.out_words.map((w) => (
                      <li key={w}>
                        <button
                          type="button"
                          aria-label={`Stop counting ${w} as money out`}
                          onClick={() => setAmount({ ...a, out_words: a.out_words.filter((x) => x !== w) }, ['amount', 'direction'])}
                          className="rounded-full bg-surface-2 px-3 py-1 font-mono text-small text-ink hover:bg-line focus-visible:outline-2 focus-visible:outline-accent"
                        >
                          {w} <span aria-hidden="true">{'×'}</span>
                        </button>
                      </li>
                    ))}
                    {words
                      .filter((w) => !a.out_words.includes(w))
                      .map((w) => (
                        <li key={w}>
                          <button
                            type="button"
                            aria-label={`Add ${w} to the words for money out`}
                            onClick={() => countOut(w)}
                            className="rounded-full border border-dashed border-line px-3 py-1 font-mono text-small text-muted hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent"
                          >
                            + {w}
                          </button>
                        </li>
                      ))}
                  </ul>
                  {words.length > 0 && <p className="mt-1 text-small text-muted">Njord found {listed(words)} in this column.</p>}
                </div>
              </div>
            </>
          )}
        </div>

        <div className="space-y-4 border-t border-line pt-4">
          <FieldRow id={id('balance')} label="Balance" optional warn={marked('balance')}>
            {(d, ring) => <ColumnSelect id={id('balance')} value={mapping.balance} header={header} none="None in this file" describedBy={d} className={ring} onChange={(v) => change({ ...mapping, balance: v }, ['balance'])} />}
          </FieldRow>
          <FieldRow id={id('account')} label="Account" optional hint="Only when one file holds several accounts.">
            {(d) => <ColumnSelect id={id('account')} value={mapping.account} header={header} none="None" describedBy={d} onChange={(v) => change({ ...mapping, account: v }, [])} />}
          </FieldRow>
          <FieldRow id={id('category')} label="Category" optional hint="The bank’s own categories, if it has them.">
            {(d) => <ColumnSelect id={id('category')} value={mapping.category} header={header} none="None" describedBy={d} onChange={(v) => change({ ...mapping, category: v }, [])} />}
          </FieldRow>
          {(marked('decimal') || mapping.decimal === ',') && (
            <div className={clsx('grid gap-1 medium:gap-3', LABEL)}>
              <p className="pt-1.5 text-sm text-ink">Decimal mark</p>
              <div>
                <SegmentedControl<'.' | ','> label="Decimal mark" options={[{ value: '.', label: '1,234.56' }, { value: ',', label: '1.234,56' }]} value={mapping.decimal} onChange={(v) => change({ ...mapping, decimal: v }, ['decimal'])} />
                {marked('decimal') && <Warn id={id('decimal-check')} />}
              </div>
            </div>
          )}
          <FieldRow id={id('currency')} label="Currency" warn={marked('currency')}>
            {(d, ring) => (
              <Select id={id('currency')} aria-describedby={d} className={ring} value={mapping.currency} onChange={(e) => change({ ...mapping, currency: e.target.value }, ['currency'])}>
                {currencies.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            )}
          </FieldRow>
        </div>
      </>
    )

    const fixes = suggest.length > 0 ? suggest.map((w) => (
      <Button key={w} type="button" variant="ghost" onClick={() => countOut(w)}>
        {`Count ${w} as money out`}
      </Button>
    )) : null
    reading = (
      <div className={clsx('space-y-5', (loading || outOfDate) && 'opacity-70')} aria-busy={loading}>
        {outOfDate && <p className="rounded-control bg-warn/10 p-3 text-sm font-semibold text-warn">This reading is out of date: fix the columns on the left and it updates.</p>}
        <section>
          <h3 className="text-sm font-semibold text-ink">
            The file <span className="ml-1 text-small font-normal text-muted">First 5 rows, as they are</span>
          </h3>
          <div className="mt-2">
            <FileTable preview={preview} peek={preview.raw_rows} warnRoles={warnRoles} />
          </div>
        </section>
        <section>
          <h3 className="text-sm font-semibold text-ink">
            As Njord reads them <span className="ml-1 text-small font-normal text-muted">Updates as you change the columns</span>
          </h3>
          <div className="mt-2">
            <ReadingTable preview={preview} currency={mapping.currency} />
          </div>
          {preview.errors > 0 && <p className="mt-2 text-small text-warn">{preview.errors === 1 ? '1 row' : `${preview.errors} rows`} could not be read.</p>}
        </section>
        <Proof preview={preview} fixes={fixes} />
      </div>
    )
  }

  return (
    <Modal title="Show Njord the columns" onClose={onClose} wide>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (settled && bankName && !saving) void save()
        }}
      >
        <p className="mb-5 text-sm text-muted">
          <span>{mapping ? subtitle : 'Njord is reading the file.'}</span> <span className="font-mono text-small">{file.name}</span>
          {preview && ` · ${preview.row_count} rows, ${preview.header.length} columns`}
        </p>
        {loadError && !preview && <ErrorText>{loadError}</ErrorText>}
        {mapping && preview && (
          <div className="grid gap-6 medium:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            <div className="space-y-5">
              <div>
                <label htmlFor={id('bank')} className="mb-1 block text-sm font-semibold text-ink">
                  Which bank is this?
                </label>
                <Input
                  id={id('bank')}
                  value={bank}
                  maxLength={120}
                  aria-invalid={bankError ? true : undefined}
                  aria-describedby={bankError ? id('bank-error') : undefined}
                  onChange={(e) => {
                    setBank(e.target.value)
                    setBankError(null)
                  }}
                />
                {bankError && (
                  <p id={id('bank-error')} role="alert" className="mt-1 text-sm text-danger">
                    {bankError}
                  </p>
                )}
              </div>
              <div>
                <p className="mb-2 text-sm font-semibold text-ink">What kind of account is it?</p>
                <SegmentedControl<'plain' | 'owed'>
                  label="What kind of account is it?"
                  options={[
                    { value: 'plain', label: 'Everyday or savings' },
                    { value: 'owed', label: 'Card or loan' },
                  ]}
                  value={mapping.balance_owed ? 'owed' : 'plain'}
                  onChange={(k) => change({ ...mapping, balance_owed: k === 'owed' }, [])}
                />
              </div>
              {form}
            </div>
            <div className="min-w-0">
              {loadError && (
                <div className="mb-3">
                  <ErrorText>{loadError}</ErrorText>
                </div>
              )}
              {reading}
            </div>
          </div>
        )}
        {saveError && (
          <div className="mt-4">
            <ErrorText>{saveError}</ErrorText>
          </div>
        )}
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
          <p className="min-w-0 flex-1 text-small text-muted">
            {preview?.balance_check.state === 'bad'
              ? 'You can still save. Balances from this file will not be recorded while rows do not add up.'
              : `Next time a ${bankName || 'bank’s'} file with these columns goes straight through.`}
          </p>
          <div className="flex gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!settled || !bankName || saving}>
              Save and continue
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  )
}
