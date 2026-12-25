import clsx from 'clsx'
import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react'

// Where statements are dropped or picked. Shows a ready state while files are held over it, and
// stops a file let go beside it from making the browser open it in place of the page.
// `tone` is for the start page, where the drop zone is the page's one accent ('accent') until the
// import is done ('quiet'). `title` and `hint` replace the Inbox's words.
export function DropZone({
  onFiles,
  busy,
  disabled,
  compact,
  tone,
  title = 'Add PDFs or CSVs',
  hint = 'Drop them here or choose them. Njord works out which account each is.',
}: {
  onFiles: (files: File[]) => void
  busy?: boolean
  disabled?: boolean // while an import runs: nothing can be added
  compact?: boolean
  tone?: 'accent' | 'quiet'
  title?: string
  hint?: string
}) {
  // A drag fires enter and leave for every child it crosses, so count them rather than flip a flag.
  const [held, setHeld] = useState<number | null>(null)
  const depth = useRef(0)
  const carriesFiles = (e: DragEvent) => [...(e.dataTransfer?.types ?? [])].includes('Files')
  const onEnter = (e: DragEvent) => {
    if (!carriesFiles(e)) return
    e.preventDefault()
    depth.current += 1
    setHeld(e.dataTransfer.items?.length ?? e.dataTransfer.files?.length ?? 0)
  }
  const onLeave = (e: DragEvent) => {
    if (!carriesFiles(e)) return
    depth.current = Math.max(0, depth.current - 1)
    if (depth.current === 0) setHeld(null)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    depth.current = 0
    setHeld(null)
    const list = [...e.dataTransfer.files]
    if (list.length && !disabled) onFiles(list)
  }
  useEffect(() => {
    const stop = (e: globalThis.DragEvent) => {
      if ([...(e.dataTransfer?.types ?? [])].includes('Files')) e.preventDefault()
    }
    window.addEventListener('dragover', stop)
    window.addEventListener('drop', stop)
    return () => {
      window.removeEventListener('dragover', stop)
      window.removeEventListener('drop', stop)
    }
  }, [])
  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const list = [...(e.target.files ?? [])]
    if (list.length) onFiles(list)
    e.target.value = ''
  }

  return (
    <div
      data-testid="drop-zone"
      data-dragging={held !== null}
      data-tone={tone}
      onDragEnter={onEnter}
      onDragLeave={onLeave}
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDrop}
      className={clsx(
        'relative rounded-tile border-2 transition-colors duration-150 ease-corriente',
        compact ? 'p-4' : 'p-8',
        held !== null ? 'border-solid border-accent bg-surface-2' : tone === 'accent' ? 'border-dashed border-accent bg-surface' : 'border-dashed border-line bg-surface',
      )}
    >
      <label className={clsx('flex cursor-pointer items-center gap-4 text-left', held !== null && 'invisible')}>
        <span aria-hidden="true" className={clsx('grid size-10 shrink-0 place-items-center rounded-full', tone === 'accent' ? 'bg-accent text-page' : tone === 'quiet' ? 'bg-surface-2 text-muted' : 'bg-surface-2 text-accent')}>
          <svg viewBox="0 0 20 20" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M10 15V4M5 8.5 10 4l5 4.5" />
          </svg>
        </span>
        <span>
          <span className="block text-heading font-semibold text-ink">{title}</span>
          <span className="block text-sm text-muted">{disabled ? 'Importing… add more when it has finished.' : busy ? 'Reading the files…' : hint}</span>
        </span>
        <input type="file" disabled={disabled} multiple accept=".pdf,.csv,application/pdf,text/csv" onChange={onPick} className="sr-only" aria-label="Statements (PDF or CSV)" />
      </label>
      {held !== null && (
        <p role="status" className="pointer-events-none absolute inset-0 flex items-center justify-center text-base font-medium text-ink">{`Release to add ${held} file${held === 1 ? '' : 's'}`}</p>
      )}
    </div>
  )
}
