import { ArrowDownWideNarrow, ArrowLeft, ArrowUpNarrowWide } from 'lucide-react'
import { useState } from 'react'
import { isUnfinished, type Run } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Pagination } from '@/components/common/Pagination'
import { PageLayout } from '@/components/page/PageLayout'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { detailHref } from '@/hooks/useHashRoute'
import { useRunLogPages } from '@/hooks/useRunLogPages'
import { formatDuration } from '@/lib/duration'
import { RunLogList } from './RunLogList'
import { StatusBadge } from './StatusBadge'

/** One line about the run, so the logs are in context. */
function RunSummary({ run }: { run: Run }) {
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <StatusBadge status={run.status} />
      <span>
        Started {new Date(run.started_at).toLocaleString()}
        {run.finished_at && ` · took ${formatDuration(run.started_at, run.finished_at)}`}
      </span>
    </span>
  )
}

interface Props {
  /** The task, which the Back button returns to. */
  taskId: string
  runId: string
}

/** A run's logs on a page of their own, 10 at a time, so a long run isn't rendered at
 * once. The oldest log is first by default. */
export function RunLogsPage({ taskId, runId }: Props) {
  const [order, setOrder] = useState<'asc' | 'desc'>('asc')

  return (
    <PageLayout
      title="Logs"
      actions={
        <>
          <Button asChild variant="ghost" size="sm">
            <a href={detailHref('task', taskId)}>
              <ArrowLeft /> Back
            </a>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label={`Sort by time, ${order === 'asc' ? 'oldest' : 'newest'} first`}
            onClick={() => setOrder(order === 'asc' ? 'desc' : 'asc')}
          >
            {order === 'asc' ? <ArrowUpNarrowWide /> : <ArrowDownWideNarrow />}
            {order === 'asc' ? 'Oldest first' : 'Newest first'}
          </Button>
        </>
      }
    >
      {/* Keyed by the order, so changing it starts again from the first page */}
      <RunLogPages key={order} runId={runId} order={order} />
    </PageLayout>
  )
}

function RunLogPages({ runId, order }: { runId: string; order: 'asc' | 'desc' }) {
  const { logs, run, error, page, pages, setPage, total } = useRunLogPages(runId, order)

  return (
    <>
      {run && <RunSummary run={run} />}
      {error && <ErrorAlert>Could not load logs: {error}</ErrorAlert>}
      {!logs && !error && <Skeleton className="h-48" />}
      {logs?.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {run && isUnfinished(run.status) ? 'No logs yet' : 'This run has no logs'}
        </p>
      )}
      {logs && logs.length > 0 && <RunLogList logs={logs} />}
      {total > 0 && (
        <p className="text-muted-foreground text-xs tabular-nums">
          {total} {total === 1 ? 'log' : 'logs'}
        </p>
      )}
      <Pagination label="Log pages" page={page} pages={pages} onChange={setPage} />
    </>
  )
}
