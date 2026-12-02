import { useState } from 'react'
import { PageHeader } from '../../components/shell/PageHeader'
import { Button, Tabs } from '../../components/ui'
import { useUrlState } from '../../lib/useUrlState'
import ForecastCard from './ForecastCard'
import Flows from './Flows'
import Goals from './Goals'

type PlanTab = 'forecast' | 'goals' | 'scheduled'
const TABS = [
  { id: 'forecast' as const, label: 'Forecast' },
  { id: 'goals' as const, label: 'Goals' },
  { id: 'scheduled' as const, label: 'Scheduled money' },
]

// The years ahead: Forecast | Goals | Scheduled money, in ?tab=.
export default function PlanPage() {
  const [tab, setTab] = useUrlState<PlanTab>('tab', 'forecast', { values: ['forecast', 'goals', 'scheduled'] })
  const [addingGoal, setAddingGoal] = useState(false)
  const [addingFlow, setAddingFlow] = useState(false)
  return (
    <>
      <PageHeader
        title="Plan"
        sentence="Where the household is heading, the goals it is saving for, and the money it expects."
        actions={
          tab === 'goals' ? (
            <Button onClick={() => setAddingGoal(true)}>Add a goal</Button>
          ) : tab === 'scheduled' ? (
            <Button onClick={() => setAddingFlow(true)}>Add scheduled money</Button>
          ) : undefined
        }
      />
      <Tabs label="Plan sections" tabs={TABS} value={tab} onChange={setTab}>
        {(t) => (t === 'forecast' ? <ForecastCard /> : t === 'goals' ? <Goals adding={addingGoal} onAdding={setAddingGoal} /> : <Flows adding={addingFlow} onAdding={setAddingFlow} />)}
      </Tabs>
    </>
  )
}
