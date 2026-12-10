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
  it('drops characters that can never be part of a number as they are typed', async () => {
    render(<Harness kind="money" currency="GBP" />)
    await userEvent.type(screen.getByLabelText('f'), 'a1b2c3.45!')
    expect(screen.getByLabelText('f')).toHaveValue('123.45')
  })

  it('keeps a number that could be misread as typed, and says why once you leave the field', async () => {
    render(
      <>
        <Harness kind="quantity" />
        <button type="button">next</button>
      </>,
    )
    const el = screen.getByLabelText('f') as HTMLInputElement
    await userEvent.type(el, '45,123')
    expect(el).toHaveValue('45,123')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument() // not while typing
    expect(el.validationMessage).toBe('45,123 could be 45123 or 45.123. Write 45123 for the whole number, or 45.123 for the decimal') // a form will not send it
    await userEvent.click(screen.getByRole('button', { name: 'next' }))
    expect(screen.getByRole('alert')).toHaveTextContent('45,123 could be 45123 or 45.123. Write 45123 for the whole number, or 45.123 for the decimal')
    expect(el).toHaveAttribute('aria-invalid', 'true')
    expect(el).toHaveClass('border-danger') // the outline itself turns red, not only the line underneath
    expect(el).not.toHaveClass('border-line')
    expect(el).toHaveAccessibleDescription('45,123 could be 45123 or 45.123. Write 45123 for the whole number, or 45.123 for the decimal')
    await userEvent.clear(el)
    await userEvent.type(el, '45.123')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(el.validationMessage).toBe('')
    expect(el).not.toHaveAttribute('aria-invalid')
  })

  it('says why when a form is sent with a number it cannot read', async () => {
    render(
      <form onSubmit={(e) => e.preventDefault()}>
        <Harness kind="money" currency="GBP" />
        <button type="submit">Save</button>
      </form>,
    )
    await userEvent.type(screen.getByLabelText('f'), '1.239')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.getByRole('alert')).toHaveTextContent('GBP amounts have at most 2 decimals')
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
    expect(el).not.toHaveAttribute('pattern')
  })

  it('leaves a plain Input untouched', async () => {
    render(<Input aria-label="plain" />)
    await userEvent.type(screen.getByLabelText('plain'), 'a-1!')
    expect(screen.getByLabelText('plain')).toHaveValue('a-1!')
  })
})
