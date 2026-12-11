import { ArrowLeft, ScrollText } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { getRun, isUnfinished, type RunDetail } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { PageLayout } from '@/components/page/PageLayout'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { detailHref, runLogsHref } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { taskTitle } from '@/lib/utils'
import { RunActivity } from './RunActivity'
import { RunFacts } from './RunFacts'
import { RunLogPreview } from './RunLogPreview'
import { RunOutcome } from './RunOutcome'
import { StatusBadge } from './StatusBadge'

const POLL_MS = 3000

/** The task the run belongs to, and the run's logs, which keep a page of their own. The
 * task comes from the run, so a link with another task in it still goes to the right one. */
function Actions({ run }: { run: RunDetail }) {
  return (
    <>
      <Button asChild variant="ghost" size="sm">
        <a href={detailHref('task', run.task.id)}>
          <ArrowLeft /> Back to task
        </a>
      </Button>
      <Button asChild variant="outline" size="sm">
        <a href={runLogsHref(run.task.id, run.id)}>
          <ScrollText /> See logs
        </a>
      </Button>
    </>
  )
}

function Details({ run }: { run: RunDetail }) {
  const active = isUnfinished(run.status)
  return (
    <section className="grid min-w-0 gap-5" aria-label="Run">
      <div className="grid gap-1">
        <p className="text-muted-foreground text-xs">Task</p>
        <a className="w-fit text-sm underline" href={detailHref('task', run.task.id)}>
          {taskTitle(run.task)}
        </a>
      </div>
      <RunFacts run={run} />
      {run.result && (
        <div className="grid min-w-0 gap-3">
          <h2 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">
            {run.status === 'failed' ? 'Error' : 'Result'}
          </h2>
          <RunOutcome run={run} />
        </div>
      )}
      {active && (
        <div className="grid min-w-0 gap-3">
          <h2 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">Activity</h2>
          <RunActivity run={run} />
        </div>
      )}
      {!run.result && !active && <p className="text-muted-foreground text-sm">This run reported no result</p>}
      <RunLogPreview taskId={run.task.id} runId={run.id} polling={active} />
    </section>
  )
}

/** One run on its own page, so it can be opened directly rather than from its task: its
 * status, model, times, tokens, and its result or error, with the activity of one that's
 * still going. Its logs keep a page of their own, which a long run needs. */
export function RunPage({ runId }: { runId: string }) {
  const fetcher = useCallback(() => getRun(runId), [runId])
  // A run that has ended doesn't change, so it isn't polled
  const [ended, setEnded] = useState(false)
  const { data, error } = usePolling(fetcher, ended ? null : POLL_MS)
  const run = data?.id === runId ? data : null

  useEffect(() => {
    if (data && !isUnfinished(data.status)) setEnded(true)
  }, [data])

  return (
    <PageLayout
      title={
        <>
          Run
          {run && <StatusBadge status={run.status} />}
        </>
      }
      actions={run && <Actions run={run} />}
    >
      {run ? (
        <Details run={run} />
      ) : error ? (
        <ErrorAlert>{error}</ErrorAlert>
      ) : (
        <Skeleton className="h-64" />
      )}
    </PageLayout>
  )
}
