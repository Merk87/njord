import { evenShares, formatTotal, sharesTotal } from '../lib/shares'
import type { Member } from '../types'
import { Button, Input, Label } from './ui'

export type ShareValues = Record<number, string>

export const isCompleteOwnership = (values: ShareValues) => sharesTotal(Object.values(values)) === 10000

export default function OwnerShares({ members, values, onChange }: { members: Member[]; values: ShareValues; onChange: (v: ShareValues) => void }) {
  const total = sharesTotal(Object.values(values))
  const ok = total === 10000
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 text-sm text-muted">Ownership</legend>
      <div className="flex flex-wrap items-end gap-3">
        {members.map((m) => (
          <Label key={m.id} text={`${m.name} share (%)`}>
            <Input kind="percent" value={values[m.id] ?? ''} onChange={(e) => onChange({ ...values, [m.id]: e.target.value })} className="w-28" />
          </Label>
        ))}
        <Button
          type="button"
          variant="ghost"
          onClick={() => {
            const shares = evenShares(members.length)
            onChange(Object.fromEntries(members.map((m, i) => [m.id, shares[i]])))
          }}
        >
          Split evenly
        </Button>
      </div>
      <p className={`text-sm ${ok ? 'text-ok' : 'text-danger'}`}>
        {total === null ? 'Enter shares as percentages with up to 2 decimals' : `Total ${formatTotal(total)}${ok ? '' : ' – must be 100.00%'}`}
      </p>
    </fieldset>
  )
}
