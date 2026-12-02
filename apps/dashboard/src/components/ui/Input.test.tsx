import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { Input } from '.'
import type { Kind, Opts } from '../../lib/inputs'

function Harness({ kind, label = 'f', ...opts }: { kind: Kind; label?: string } & Opts) {
  const [v, setV] = useState('')
  return <Input aria-label={label} kind={kind} value={v} onChange={(e) => setV(e.target.value)} {...opts} />
}

describe('Input with a kind', () => {
  it('drops invalid characters as they are typed', async () => {
    render(<Harness kind="money" currency="GBP" />)
    await userEvent.type(screen.getByLabelText('f'), 'a1b,2c3.456!')
    expect(screen.getByLabelText('f')).toHaveValue('1,23.45')
  })

  it('sanitises pasted text', async () => {
    render(<Harness kind="ticker" />)
    await userEvent.click(screen.getByLabelText('f'))
    await userEvent.paste('brk.b; DROP')
    expect(screen.getByLabelText('f')).toHaveValue('BRK.BDROP')
  })

  it('keeps the caret after the character just typed in the middle of the text', async () => {
    render(<Harness kind="integer" digits={6} />)
    const el = screen.getByLabelText('f') as HTMLInputElement
    await userEvent.type(el, '1234')
    el.setSelectionRange(2, 2)
    await userEvent.keyboard('x9')
    expect(el).toHaveValue('12934')
    expect(el.selectionStart).toBe(3)
  })

  it('sets keyboard, pattern and length attributes', () => {
    render(<Harness kind="rate" negative />)
    const el = screen.getByLabelText('f')
    expect(el).toHaveAttribute('inputmode', 'decimal')
    expect(el).toHaveAttribute('maxlength', '9')
    expect(el).toHaveAttribute('pattern')
  })

  it('leaves a plain Input untouched', async () => {
    render(<Input aria-label="plain" />)
    await userEvent.type(screen.getByLabelText('plain'), 'a-1!')
    expect(screen.getByLabelText('plain')).toHaveValue('a-1!')
  })
})
