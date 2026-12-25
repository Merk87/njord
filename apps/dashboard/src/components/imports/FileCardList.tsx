import type { Card } from './fileCards'
import { FileCard, type CardActions, type Waiting } from './FileCard'

// The cards for the files held, in the order they were read. Files still being read have a card too.
export function FileCardList({ cards, reading = [], files, variant, actions, waiting }: { cards: Card[]; reading?: string[]; files: File[]; variant: 'start' | 'inbox'; actions: CardActions; waiting: Waiting }) {
  const pending: Card[] = reading.map((name) => ({ entry: { file: { name, error: null, targets: [] }, target: null, first: true }, state: 'reading' }))
  return (
    <ul className="space-y-3">
      {[...cards, ...pending].map((card) => (
        <li key={`${card.entry.file.name}::${card.entry.target?.key ?? ''}`}>
          <FileCard card={card} variant={variant} held={files.find((f) => f.name === card.entry.file.name)} actions={actions} waiting={waiting} />
        </li>
      ))}
    </ul>
  )
}
