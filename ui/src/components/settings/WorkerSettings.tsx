import { useState } from 'react'
import { updateWorkerConfig, type WorkerConfig } from '@/api'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: WorkerConfig
  onSaved: () => Promise<void>
}

const RUNS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

export function WorkerSettings({ saved, onSaved }: Props) {
  const [runs, setRuns] = useState(saved.max_concurrent_runs)

  async function save() {
    await updateWorkerConfig({ max_concurrent_runs: runs })
    await onSaved()
  }

  return (
    <SettingsCard
      title="Task runs"
      description="How many tasks the worker does at once. The rest wait their turn, so they start as soon as one ends instead of at the next minute. Each run gets its own sandbox, so more at once needs more memory."
      onSave={save}
      unsavedKey={String(runs)}
    >
      <div className="grid gap-1">
        <Label htmlFor="max-concurrent-runs">Tasks at once</Label>
        <NativeSelect
          id="max-concurrent-runs"
          value={runs}
          onChange={(e) => setRuns(Number(e.target.value))}
          aria-describedby="max-concurrent-runs-help"
          className="w-36"
        >
          {RUNS.map((count) => (
            <option key={count} value={count}>
              {count}
            </option>
          ))}
        </NativeSelect>
        <p id="max-concurrent-runs-help" className="text-muted-foreground text-sm">
          Changes apply to tasks that start next. A run already going isn&apos;t affected.
        </p>
      </div>
    </SettingsCard>
  )
}
