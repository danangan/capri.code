import { useCallback } from 'react'
import { getTask, type ModelList } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { PageLayout } from '@/components/page/PageLayout'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { TaskForm } from './TaskForm'

interface Props {
  models: ModelList | null
  refreshModels: () => Promise<void>
  modelsError?: string | null
  id: string
  onSaved: () => void
  onCancel: () => void
}

export function TaskEdit({ models, refreshModels, modelsError = null, id, onSaved, onCancel }: Props) {
  const fetcher = useCallback(() => getTask(id), [id])
  // Loaded once, so polling doesn't overwrite what the user types
  const { data: task, error } = usePolling(fetcher, null)

  if (!task) {
    return (
      <PageLayout title="Edit task">
        {error ? <ErrorAlert>{error}</ErrorAlert> : <Skeleton className="h-96" />}
      </PageLayout>
    )
  }

  return (
    <TaskForm
      key={task.id}
      models={models}
      refreshModels={refreshModels}
      modelsError={modelsError}
      task={task}
      onSaved={onSaved}
      onCancel={onCancel}
    />
  )
}
