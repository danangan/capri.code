import { Check, Copy, Ellipsis, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { deleteTask, type Task } from '@/api'
import { DeleteDialog } from '@/components/common/DeleteButton'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useCopy } from '@/hooks/useCopy'

interface Props {
  task: Task
  onDeleted: () => void
}

export function TaskOptions({ task, onDeleted }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { copied, copy } = useCopy()
  const deleteDisabledReason =
    task.status === 'running' || task.status === 'cancelling' || task.status === 'interrupted'
      ? "A running task can't be deleted"
      : undefined

  return (
    <>
      <Popover open={menuOpen} onOpenChange={setMenuOpen}>
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label="Task options" title="Task options">
            <Ellipsis />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-64 gap-1 p-1">
          <Button variant="ghost" size="sm" className="justify-start" onClick={() => copy(task.id)}>
            {copied ? <Check /> : <Copy />} {copied ? 'Copied' : 'Copy task ID'}
          </Button>
          <p className="text-muted-foreground px-2.5 font-mono text-xs break-all">{task.id}</p>
          <p className="text-muted-foreground px-2.5 pb-1 text-xs">
            Created {new Date(task.created_at).toLocaleString()}
          </p>
          <Button
            variant="ghost"
            size="sm"
            className="text-destructive hover:text-destructive justify-start"
            disabled={deleteDisabledReason !== undefined}
            aria-describedby={deleteDisabledReason ? 'task-delete-reason' : undefined}
            onClick={() => {
              setMenuOpen(false)
              setDeleting(true)
            }}
          >
            <Trash2 /> Delete
          </Button>
          {deleteDisabledReason && (
            <p id="task-delete-reason" className="text-muted-foreground px-2.5 pb-1 text-xs">
              {deleteDisabledReason}
            </p>
          )}
        </PopoverContent>
      </Popover>
      <DeleteDialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this task?"
        description="This can't be undone. It also deletes the task's schedule, runs and logs. Any branch or pull request it created stays on GitHub."
        onDelete={() => deleteTask(task.id)}
        onDeleted={onDeleted}
      />
    </>
  )
}
