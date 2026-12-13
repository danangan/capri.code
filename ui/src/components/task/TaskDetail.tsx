import { CalendarClock, Coins, FolderGit2, Pencil, Pin, PinOff, Sparkles, Timer } from 'lucide-react'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { getTask, getTaskTokens, isUnfinished, listModels, pinTask, unpinTask, type Task } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { RelativeTime } from '@/components/common/RelativeTime'
import { PageLayout } from '@/components/page/PageLayout'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { editTaskHref } from '@/hooks/useHashRoute'
import { useAction } from '@/hooks/useAction'
import { usePolling } from '@/hooks/usePolling'
import { describeCron } from '@/lib/schedule'
import { formatTokens } from '@/lib/tokens'
import { taskTitle } from '@/lib/utils'
import { CancelTaskButton } from './CancelTaskButton'
import { DisabledBadge } from './DisabledBadge'
import { DisableTaskButton } from './DisableTaskButton'
import { RetryTaskButton } from './RetryTaskButton'
import { RunList } from './RunList'
import { StatusBadge } from './StatusBadge'
import { TaskInstruction } from './TaskInstruction'
import { TaskOptions } from './TaskOptions'

const POLL_MS = 3000

function Fact({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 items-start gap-2">
      <span className="text-muted-foreground mt-0.5 shrink-0 [&_svg]:size-4" aria-hidden>
        {icon}
      </span>
      <dl className="min-w-0">
        <dt className="text-muted-foreground text-xs">{label}</dt>
        <dd className="text-sm break-words">{children}</dd>
      </dl>
    </div>
  )
}

function ModelName({ task }: { task: Task }) {
  const { data: models } = usePolling(listModels, null)
  if (task.model) return <>{task.model}</>
  return <>{models?.default ? `${models.default} (default)` : 'Default model'}</>
}

function TaskTokens({ taskId, status }: { taskId: string; status: string }) {
  const [tokens, setTokens] = useState<{ input_tokens: number; output_tokens: number } | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const data = await getTaskTokens(taskId)
        if (!cancelled) setTokens(data)
      } catch {
        // totals are optional; the page still shows the task and runs
      }
    }

    // Refresh with the task refresh: on mount and when the task status changes,
    // so final totals appear after an active run ends without a separate interval.
    load()
    return () => {
      cancelled = true
    }
  }, [taskId, status])

  if (!tokens || (tokens.input_tokens === 0 && tokens.output_tokens === 0)) return null
  return (
    <Fact icon={<Coins />} label="Tokens used">
      <span className="tabular-nums">
        {formatTokens(tokens.input_tokens)} in · {formatTokens(tokens.output_tokens)} out
      </span>
      <span className="text-muted-foreground"> (all runs)</span>
    </Fact>
  )
}

/** One line under the title: what kind of task it is and when it last changed or runs next. */
function Summary({ task }: { task: Task }) {
  return (
    <p className="text-muted-foreground text-sm">
      {task.schedule ? describeCron(task.schedule) : 'One-time'}
      {task.next_run_at && (
        <>
          {' · Next run '}
          <RelativeTime value={task.next_run_at} />
        </>
      )}
      {' · Updated '}
      <RelativeTime value={task.updated_at} />
    </p>
  )
}

interface DetailsProps {
  task: Task
  error: string | null
  onChanged: () => Promise<void>
  onDeleted: () => void
}

/** Everything about the task, without its runs. */
function Details({ task, error, onChanged, onDeleted }: DetailsProps) {
  const finished = task.status === 'failed' || task.status === 'cancelled' || task.status === 'success'
  // A schedule that hasn't run yet can be tried without waiting for its next run
  const waiting = task.status === 'scheduled'
  const running = task.status === 'pending' || task.status === 'running' || task.status === 'interrupted'
  const { pending: pinning, error: pinError, run: runPin } = useAction()

  function togglePin() {
    runPin(async () => {
      await (task.pinned ? unpinTask(task.id) : pinTask(task.id))
      await onChanged()
    })
  }

  return (
    <section className="grid min-w-0 gap-5" aria-label="Details">
      <header className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="grid min-w-0 flex-1 basis-72 gap-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="min-w-0 text-xl font-semibold text-balance break-words">{taskTitle(task)}</h1>
            <StatusBadge status={task.status} />
            {task.disabled && <DisabledBadge />}
          </div>
          <Summary task={task} />
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {finished && !task.disabled && (
            <RetryTaskButton
              key={`retry-${task.id}`}
              id={task.id}
              variant="default"
              label={task.status === 'success' ? 'Run again' : 'Retry'}
              pendingLabel={task.status === 'success' ? 'Starting…' : 'Retrying…'}
              onRetried={onChanged}
            />
          )}
          {waiting && !task.disabled && (
            <RetryTaskButton
              key={`run-now-${task.id}`}
              id={task.id}
              variant="default"
              label="Run now"
              pendingLabel="Starting…"
              onRetried={onChanged}
            />
          )}
          {running && (
            <CancelTaskButton
              key={`cancel-${task.id}`}
              id={task.id}
              scheduled={task.schedule !== null}
              onCancelled={onChanged}
            />
          )}
          {task.schedule && (
            <DisableTaskButton
              key={`disable-${task.id}`}
              id={task.id}
              disabled={task.disabled}
              onChanged={onChanged}
            />
          )}
          <Button asChild variant="outline" size="sm">
            <a href={editTaskHref(task.id)}>
              <Pencil /> Edit
            </a>
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={pinning}
            aria-pressed={task.pinned}
            aria-label={task.pinned ? 'Unpin task' : 'Pin task'}
            title={task.pinned ? 'Unpin task' : 'Pin task'}
            onClick={togglePin}
          >
            {task.pinned ? <PinOff /> : <Pin />} {task.pinned ? 'Pinned' : 'Pin'}
          </Button>
          <TaskOptions key={task.id} task={task} onDeleted={onDeleted} />
        </div>
      </header>

      <TaskInstruction key={task.id} instruction={task.instruction} />

      <div className="grid gap-4 sm:grid-cols-3">
        <Fact icon={<FolderGit2 />} label={task.repos.length > 1 ? 'Repositories' : 'Repository'}>
          {task.repos.length > 0 ? (
            <ul className="grid gap-0.5">
              {task.repos.map((repo) => (
                <li key={repo} className="break-all">
                  {repo}
                </li>
              ))}
            </ul>
          ) : (
            <span className="text-muted-foreground">None</span>
          )}
        </Fact>
        <Fact icon={<Sparkles />} label="Model">
          <ModelName task={task} />
        </Fact>
        <Fact icon={<Timer />} label="Timeout">
          {task.timeout_minutes} {task.timeout_minutes === 1 ? 'minute' : 'minutes'}
        </Fact>
        <TaskTokens taskId={task.id} status={task.status} />
        {task.schedule && (
          <Fact icon={<CalendarClock />} label="Schedule">
            {describeCron(task.schedule)}
            <span className="text-muted-foreground"> ({task.timezone})</span>
          </Fact>
        )}
      </div>

      {task.system_prompt && (
        <details className="group">
          <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer text-sm">
            Custom system prompt
          </summary>
          <p className="bg-muted mt-2 rounded-xl p-4 text-sm break-words whitespace-pre-wrap">
            {task.system_prompt}
          </p>
        </details>
      )}
      {pinError && <ErrorAlert>{pinError}</ErrorAlert>}
      {error && <ErrorAlert>Refresh failed: {error}</ErrorAlert>}
    </section>
  )
}

interface Props {
  id: string
  onChanged: () => void
  onDeleted: () => void
}

export function TaskDetail({ id, onChanged, onDeleted }: Props) {
  const fetcher = useCallback(() => getTask(id), [id])
  // A task that is no longer active doesn't change, so it isn't polled. User actions
  // (retry/cancel/disable/edit/pin) refresh explicitly via handleChanged.
  const [polling, setPolling] = useState(true)
  const { data, error, refresh } = usePolling(fetcher, polling ? POLL_MS : null)
  const task = data?.id === id ? data : null

  useEffect(() => {
    if (data?.id === id) setPolling(isUnfinished(data.status))
  }, [data, id])

  // Otherwise, the sidebar shows the old one until its next refresh
  const status = task?.status
  useEffect(() => {
    if (status) onChanged()
  }, [status, onChanged])

  const handleChanged = useCallback(async () => {
    onChanged()
    await refresh()
  }, [onChanged, refresh])

  return (
    <PageLayout>
      {task ? (
        <Details task={task} error={error} onChanged={handleChanged} onDeleted={onDeleted} />
      ) : error ? (
        <ErrorAlert>{error}</ErrorAlert>
      ) : (
        <Skeleton className="h-96" />
      )}

      {/* Its own request, so the runs load alongside the details rather than after them */}
      {(!error || task) && (
        <section className="grid min-w-0 gap-3 border-t pt-6" aria-labelledby="runs-heading">
          <RunList
            key={id}
            taskId={id}
            polling={!task || isUnfinished(task.status)}
            nextRunAt={task?.next_run_at}
          />
        </section>
      )}
    </PageLayout>
  )
}
