import { useCallback, useState, type ReactNode } from 'react'
import { isUnfinished, listRuns, type RunStatus } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { RelativeTime } from '@/components/common/RelativeTime'
import { Skeleton } from '@/components/ui/skeleton'
import { usePages } from '@/hooks/usePages'
import { Pagination } from '@/components/common/Pagination'
import { SortControl, type SortDirection } from '@/components/common/SortControl'
import { NativeSelect } from '@/components/ui/native-select'
import { Label } from '@/components/ui/label'
import { RunItem } from './RunItem'

const POLL_MS = 3000

const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  running: 'In progress',
  success: 'Success',
  failed: 'Failed',
  cancelling: 'Cancelling',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}

interface Props {
  taskId: string
  /** Whether the runs can change. */
  polling: boolean
  /** The task's next scheduled run, for the empty list. */
  nextRunAt?: string | null
}

/** Filter by status, sort by start date, paginate by 10. */
export function RunList({ taskId, polling, nextRunAt }: Props) {
  const [status, setStatus] = useState('')
  const [order, setOrder] = useState<SortDirection>('desc')

  const filters = (
    <div className="flex flex-wrap items-center gap-2">
      <Label htmlFor="run-status" className="sr-only">
        Status
      </Label>
      <NativeSelect
        id="run-status"
        className="h-8 text-sm"
        value={status}
        onChange={(e) => setStatus(e.target.value)}
      >
        <option value="">All statuses</option>
        {Object.entries(RUN_STATUS_LABELS).map(([value, label]) => (
          <option key={value} value={value}>{label}</option>
        ))}
      </NativeSelect>
      <SortControl direction={order} onDirectionChange={setOrder} />
    </div>
  )

  return (
    // Keyed by filters so changing them resets to the first page
    <RunPages
      key={`${taskId}:${status}:${order}`}
      taskId={taskId}
      polling={polling}
      status={status}
      order={order}
      filtered={status !== '' || order !== 'desc'}
      filters={filters}
      nextRunAt={nextRunAt}
    />
  )
}

function RunPages({
  taskId,
  polling,
  status,
  order,
  filtered,
  filters,
  nextRunAt,
}: {
  taskId: string
  polling: boolean
  status: string
  order: SortDirection
  filtered: boolean
  filters: ReactNode
  nextRunAt?: string | null
}) {
  const fetchPage = useCallback(
    (limit: number, offset: number) =>
      listRuns(taskId, limit, offset, { status: status || undefined, order }),
    [taskId, status, order],
  )
  const { items: runs, error, page, pages, setPage, total } = usePages(
    fetchPage,
    polling ? POLL_MS : null,
  )

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="runs-heading" className="text-base font-medium">
          Runs {runs && <span className="text-muted-foreground font-normal">{total}</span>}
        </h2>
        {/* Filtering or sorting fewer than 2 runs changes nothing */}
        {(filtered || total > 1) && filters}
      </div>
      {error && <ErrorAlert>Could not load runs: {error}</ErrorAlert>}
      {!runs && !error && <Skeleton className="h-24" />}
      {runs?.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {filtered ? (
            'No runs match'
          ) : nextRunAt ? (
            <>
              No runs yet. The first one starts <RelativeTime value={nextRunAt} />.
            </>
          ) : (
            'No runs yet.'
          )}
        </p>
      )}
      {runs && runs.length > 0 && (
        <ol className="grid min-w-0 gap-3">
          {runs.map((run, i) => (
            <RunItem
              key={run.id}
              taskId={taskId}
              run={run}
              active={isUnfinished(run.status)}
              defaultOpen={(i === 0 && page === 0) || isUnfinished(run.status)}
            />
          ))}
        </ol>
      )}
      <Pagination label="Runs pages" page={page} pages={pages} onChange={setPage} />
    </>
  )
}
