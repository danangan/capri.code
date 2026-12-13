import { deleteTasks, listTasks } from '@/api'
import { describeCron } from '@/lib/schedule'
import { RelativeTime } from '@/components/common/RelativeTime'
import { HistoryList, type FilterSelect } from '@/components/history/HistoryList'
import { DisabledBadge } from '@/components/task/DisabledBadge'
import { StatusBadge } from '@/components/task/StatusBadge'
import { STATUS_LABELS } from '@/lib/status'
import { taskTitle } from '@/lib/utils'

const SELECTS: FilterSelect[] = [
  {
    name: 'scheduled',
    label: 'Type',
    options: [
      { value: '', label: 'All types' },
      { value: 'false', label: 'One-time' },
      { value: 'true', label: 'Scheduled' },
    ],
  },
  {
    name: 'status',
    label: 'Status',
    options: [
      { value: '', label: 'All statuses' },
      ...Object.entries(STATUS_LABELS).map(([value, label]) => ({ value, label })),
    ],
  },
]

export function TaskHistory({ onDeleted }: { onDeleted: () => void }) {
  return (
    <HistoryList
      section="task"
      title="Task history"
      emptyText="No tasks yet."
      searchLabel="Search tasks"
      selects={SELECTS}
      fetchPage={listTasks}
      getName={(task) => taskTitle(task)}
      deleteItems={deleteTasks}
      deleteDescription="This can't be undone. It also deletes their schedules, runs and logs. Any branches or pull requests they created stay on GitHub. Tasks that are running are kept."
      onDeleted={onDeleted}
      renderItem={(task) => (
        <>
          <div className="flex items-center justify-between gap-2">
            {/* With a title, the instruction shares its line, so every row is the same height */}
            <span className="min-w-0 truncate text-sm">
              <span className="font-medium">{taskTitle(task)}</span>
              {task.title && <span className="text-muted-foreground"> · {task.instruction}</span>}
            </span>
            <div className="flex shrink-0 items-center gap-1.5">
              {task.disabled && <DisabledBadge />}
              <StatusBadge status={task.status} />
            </div>
          </div>
          <span className="text-muted-foreground truncate text-xs">
            {task.repos.length > 0 &&
              `${task.repos[0]}${task.repos.length > 1 ? ` +${task.repos.length - 1}` : ''} · `}
            {task.schedule ? describeCron(task.schedule) : 'One-time'}
            {task.last_run_at ? (
              <>
                {' · Last run '}
                <RelativeTime value={task.last_run_at} />
              </>
            ) : (
              !task.next_run_at && (
                <>
                  {' · Created '}
                  <RelativeTime value={task.created_at} />
                </>
              )
            )}
            {task.next_run_at && (
              <>
                {' · Next run '}
                <RelativeTime value={task.next_run_at} />
              </>
            )}
          </span>
        </>
      )}
    />
  )
}
