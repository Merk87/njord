import clsx from 'clsx'
import { useId } from 'react'

// An on/off switch, label on the left. Saves on change; there is no separate Save button.
export function Toggle({
  label,
  checked,
  onChange,
  disabled,
  hideLabel,
  className,
}: {
  label: string
  checked: boolean
  onChange: (next: boolean) => void
  disabled?: boolean
  hideLabel?: boolean
  className?: string
}) {
  const id = useId()
  return (
    <span className={clsx('inline-flex items-center gap-2', className)}>
      <span id={id} className={clsx('text-sm text-ink', hideLabel && 'sr-only')}>{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={id}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={clsx(
          // The track is small; the touch target around it is 44px.
          'relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors duration-150 ease-corriente before:absolute before:-inset-2.5 before:content-[\'\']',
          'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50',
          checked ? 'bg-ink' : 'bg-line',
        )}
      >
        <span aria-hidden="true" className={clsx('size-4.5 rounded-full bg-surface shadow-tile transition-transform duration-150 ease-corriente', checked ? 'translate-x-[19px]' : 'translate-x-[3px]')} />
      </button>
    </span>
  )
}
