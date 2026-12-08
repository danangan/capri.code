import { Pause, Play } from 'lucide-react'
import { disableTask, enableTask } from '@/api'
import { Button } from '@/components/ui/button'
import { useAction } from '@/hooks/useAction'

interface Props {
  id: string
  disabled: boolean
  onChanged: () => Promise<void>
}

export function DisableTaskButton({ id, disabled, onChanged }: Props) {
  const { pending, error, run } = useAction()

  const toggle = () =>
    run(async () => {
      await (disabled ? enableTask(id) : disableTask(id))
      await onChanged()
    })

  return (
    <div className="flex items-center gap-3">
      <Button
        variant="outline"
        size="sm"
        disabled={pending}
        onClick={toggle}
        title={disabled ? 'Runs again from its next scheduled time' : 'Stops its scheduled runs'}
      >
        {disabled ? <Play /> : <Pause />}
        {disabled ? (pending ? 'Enabling…' : 'Enable') : pending ? 'Disabling…' : 'Disable'}
      </Button>
      {error && (
        <span className="text-destructive text-sm" role="alert">
          {error}
        </span>
      )}
    </div>
  )
}
