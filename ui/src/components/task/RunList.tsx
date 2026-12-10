import { ArrowDownWideNarrow, ArrowUpNarrowWide } from 'lucide-react'
import { useCallback, useState, type ReactNode } from 'react'
import { isUnfinished, listRuns, type RunStatus } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Skeleton } from '@/components/ui/skeleton'
import { usePages } from '@/hooks/usePages'
import { Pagination } from '@/components/common/Pagination'
import { NativeSelect } from '@/components/ui/native-select'
import { Label } from '@/components/ui/label'
import { Button } from '@/components/ui/button'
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
}

/** Filter by status, sort by start date, paginate by 10. */
export function RunList({ taskId, polling }: Props) {
  const [status, setStatus] = useState('')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')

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
      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-label={`Sort by date, ${order === 'desc' ? 'newest' : 'oldest'} first`}
        onClick={() => setOrder(order === 'desc' ? 'asc' : 'desc')}
      >
        {order === 'desc' ? <ArrowDownWideNarrow /> : <ArrowUpNarrowWide />}
        {order === 'desc' ? 'Newest first' : 'Oldest first'}
      </Button>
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
      filters={filters}
    />
  )
}

function RunPages({
  taskId,
  polling,
  status,
  order,
  filters,
}: {
  taskId: string
  polling: boolean
  status: string
  order: 'asc' | 'desc'
  filters: ReactNode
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
        {filters}
      </div>
      {error && <ErrorAlert>Could not load runs: {error}</ErrorAlert>}
      {!runs && !error && <Skeleton className="h-24" />}
      {runs?.length === 0 && <p className="text-muted-foreground text-sm">No runs match</p>}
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
