import { useCallback } from 'react'
import { getRunLogs } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Skeleton } from '@/components/ui/skeleton'
import { runLogsHref } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { RunLogList } from './RunLogList'

const PREVIEW = 5
const POLL_MS = 3000

/** A few of the run's logs, oldest first, so its page shows what it did without opening
 * the logs page, which pages through all of them. */
export function RunLogPreview({
  taskId,
  runId,
  polling,
}: {
  /** The task the run belongs to, which the logs page returns to. */
  taskId: string
  runId: string
  /** Whether the run can still log, and so whether to read them again. */
  polling: boolean
}) {
  const fetcher = useCallback(() => getRunLogs(runId, PREVIEW, 0, 'asc'), [runId])
  const { data, error } = usePolling(fetcher, polling ? POLL_MS : null)

  return (
    <div className="grid min-w-0 gap-3">
      <h2 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">Logs</h2>
      {error && <ErrorAlert>Could not load logs: {error}</ErrorAlert>}
      {!data && !error && <Skeleton className="h-32" />}
      {data?.items.length === 0 && <p className="text-muted-foreground text-sm">This run has no logs</p>}
      {data && <RunLogList logs={data.items} />}
      {data && data.total > PREVIEW && (
        <a className="text-muted-foreground w-fit text-sm underline" href={runLogsHref(taskId, runId)}>
          All {data.total} logs
        </a>
      )}
    </div>
  )
}
