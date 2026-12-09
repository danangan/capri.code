import { Check, Copy, Ellipsis, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { deleteTask, type Task } from '@/api'
import { DeleteDialog } from '@/components/common/DeleteButton'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useCopy } from '@/hooks/useCopy'
import { DELETE_TASK_DESCRIPTION, DELETE_TASK_TITLE, taskDeleteDisabledReason } from '@/lib/deletion'

interface Props {
  task: Task
  onDeleted: () => void
}

export function TaskOptions({ task, onDeleted }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { copied, copy } = useCopy()
  const deleteDisabledReason = taskDeleteDisabledReason(task)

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
        title={DELETE_TASK_TITLE}
        description={DELETE_TASK_DESCRIPTION}
        onDelete={() => deleteTask(task.id)}
        onDeleted={onDeleted}
      />
    </>
  )
}
