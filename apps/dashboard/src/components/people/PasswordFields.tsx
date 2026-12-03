import clsx from 'clsx'
import { useId, useState } from 'react'
import { Input } from '../ui'

export const MIN_PASSWORD = 12

// Twelve small marks that fill as you type, then the count in words: length is never colour alone.
export function LengthMarks({ length, id }: { length: number; id?: string }) {
  const enough = length >= MIN_PASSWORD
  return (
    <div id={id} className="mt-2 flex items-center gap-[3px]" aria-live="polite">
      {Array.from({ length: MIN_PASSWORD }, (_, i) => (
        <span key={i} aria-hidden="true" className={clsx('h-1.5 w-2.5 rounded-full', i < length ? (enough ? 'bg-ok' : 'bg-ink') : 'bg-line')} />
      ))}
      <span className={clsx('ml-2 text-small', enough ? 'font-semibold text-ok' : 'text-muted')}>
        {enough ? `${length} characters, enough` : `${length} of ${MIN_PASSWORD} characters`}
      </span>
    </div>
  )
}

// A new password typed twice, with a Show button, the length marks and each field's own message.
export function PasswordFields({
  password,
  confirm,
  onPassword,
  onConfirm,
  label = 'Password',
  confirmLabel = 'Type the password again',
  hint = '12 or more characters.',
  errors = {},
}: {
  password: string
  confirm: string
  onPassword: (v: string) => void
  onConfirm: (v: string) => void
  label?: string
  confirmLabel?: string
  hint?: string
  errors?: { password?: string; confirm?: string }
}) {
  const [shown, setShown] = useState(false)
  const id = useId()
  const matches = confirm.length > 0 && confirm === password
  return (
    <div className="space-y-4">
      <div>
        <label htmlFor={`${id}-pw`} className="block text-sm font-semibold text-ink">
          {label}
        </label>
        <p id={`${id}-pw-hint`} className="text-small text-muted">
          {hint}
        </p>
        <div className="relative mt-1.5">
          <Input
            id={`${id}-pw`}
            type={shown ? 'text' : 'password'}
            autoComplete="new-password"
            maxLength={500}
            value={password}
            onChange={(e) => onPassword(e.target.value)}
            aria-invalid={errors.password ? true : undefined}
            aria-describedby={clsx(`${id}-pw-hint`, `${id}-pw-marks`, errors.password && `${id}-pw-error`)}
            className="pr-20"
          />
          <button
            type="button"
            onClick={() => setShown(!shown)}
            aria-pressed={shown}
            className="absolute top-1.5 right-1.5 rounded-full bg-surface-2 px-3 py-1 text-small font-semibold text-ink focus-visible:outline-2 focus-visible:outline-accent"
          >
            {shown ? 'Hide' : 'Show'}
          </button>
        </div>
        <LengthMarks id={`${id}-pw-marks`} length={password.length} />
        {errors.password && (
          <p id={`${id}-pw-error`} className="mt-1 text-small text-danger">
            {errors.password}
          </p>
        )}
      </div>
      <div>
        <label htmlFor={`${id}-again`} className="block text-sm font-semibold text-ink">
          {confirmLabel}
        </label>
        <Input
          id={`${id}-again`}
          type={shown ? 'text' : 'password'}
          autoComplete="new-password"
          maxLength={500}
          value={confirm}
          onChange={(e) => onConfirm(e.target.value)}
          aria-invalid={errors.confirm ? true : undefined}
          aria-describedby={errors.confirm ? `${id}-again-error` : matches ? `${id}-again-ok` : undefined}
          className="mt-1.5"
        />
        {errors.confirm ? (
          <p id={`${id}-again-error`} className="mt-1 text-small text-danger">
            {errors.confirm}
          </p>
        ) : (
          matches && (
            <p id={`${id}-again-ok`} className="mt-1 text-small font-semibold text-ok">
              Both match
            </p>
          )
        )}
      </div>
    </div>
  )
}

// The messages for a new password, shared by setup and Settings.
export function passwordErrors(password: string, confirm: string): { password?: string; confirm?: string } {
  return {
    password: password.length < MIN_PASSWORD ? `The password is shorter than ${MIN_PASSWORD} characters` : undefined,
    confirm: confirm !== password ? 'The two passwords do not match' : undefined,
  }
}

// A username from a name: lowercase, no spaces, only what sign-in accepts.
export const usernameFrom = (name: string) =>
  name
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9._-]+/g, '')
    .slice(0, 100)

export const USERNAME = /^[a-z0-9._-]{3,100}$/
