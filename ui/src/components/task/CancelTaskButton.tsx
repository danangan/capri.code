import { CircleStop } from 'lucide-react'
import { cancelTask } from '@/api'
import { ConfirmButton } from '@/components/common/ConfirmButton'

interface Props {
  id: string
  scheduled: boolean
  onCancelled: () => Promise<void>
}

export function CancelTaskButton({ id, scheduled, onCancelled }: Props) {
  return (
    <ConfirmButton
      Icon={CircleStop}
      label="Cancel"
      title="Cancel this run?"
      description={`The agent stops right away. Any branch or pull request it already created stays on GitHub.${
        scheduled ? ' The schedule continues. To stop it, disable the task.' : ''
      }`}
      confirmLabel="Cancel run"
      pendingLabel="Cancelling…"
      dismissLabel="Keep running"
      variant="outline"
      onConfirm={async () => {
        await cancelTask(id)
        await onCancelled()
      }}
    />
  )
}
