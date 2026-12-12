import { ArrowLeft, Pause, Play, Search } from 'lucide-react'
import { useState } from 'react'
import { isUnfinished, type Run } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Pagination } from '@/components/common/Pagination'
import { PageLayout } from '@/components/page/PageLayout'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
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
  const [search, setSearch] = useState('')
  const activeSearch = search.trim()
  const [paused, setPaused] = useState(false)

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
          <Label htmlFor="log-sort-field" className="text-muted-foreground text-xs">
            Sort by
          </Label>
          <NativeSelect id="log-sort-field" className="h-8 text-sm" defaultValue="date">
            <option value="date">Date</option>
          </NativeSelect>
          <NativeSelect
            aria-label="Sort direction"
            className="h-8 text-sm"
            value={order}
            onChange={(e) => setOrder(e.target.value === 'desc' ? 'desc' : 'asc')}
          >
            <option value="asc">Asc</option>
            <option value="desc">Desc</option>
          </NativeSelect>
        </>
      }
    >
      <div className="relative">
        <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
        <Input
          aria-label="Search logs"
          className="pl-9"
          placeholder="Search logs"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {/* Keyed by the order and active search, so changing them starts again from the first page */}
      <RunLogPages key={order + '\0' + activeSearch} runId={runId} order={order} search={activeSearch} paused={paused} onPausedChange={setPaused} />
    </PageLayout>
  )
}

function RunLogPages({
  runId,
  order,
  search,
  paused,
  onPausedChange,
}: {
  runId: string
  order: 'asc' | 'desc'
  search: string
  paused: boolean
  onPausedChange: (paused: boolean) => void
}) {
  const { logs, run, error, page, pages, setPage, total } = useRunLogPages(runId, order, search, paused)

  return (
    <>
      {run && <RunSummary run={run} />}
      {run && isUnfinished(run.status) && (
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label={paused ? 'Resume log updates' : 'Pause log updates'}
            aria-pressed={paused}
            onClick={() => onPausedChange(!paused)}
          >
            {paused ? <Play /> : <Pause />}
            {paused ? 'Resume' : 'Pause'}
          </Button>
          <span className="text-muted-foreground text-xs">{paused ? 'Updates paused' : 'Updating live'}</span>
        </div>
      )}
      {error && <ErrorAlert>Could not load logs: {error}</ErrorAlert>}
      {!logs && !error && <Skeleton className="h-48" />}
      {logs?.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {search
            ? 'No logs match this search'
            : run && isUnfinished(run.status)
              ? 'No logs yet'
              : 'This run has no logs'}
        </p>
      )}
      {logs && logs.length > 0 && <RunLogList logs={logs} />}
      {total > 0 && (
        <p className="text-muted-foreground text-xs tabular-nums">
          {total} {total === 1 ? 'log' : 'logs'}
          {search && ' matching'}
        </p>
      )}
      <Pagination label="Log pages" page={page} pages={pages} onChange={setPage} />
    </>
  )
}
