import { useEffect, useState } from 'react'
import type { Run, RunLog } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { useLatestRunLog } from '@/hooks/useLatestRunLog'
import { formatDuration } from '@/lib/duration'

const INTERRUPTED = 'Interrupted. It continues when the worker starts again'

/** Only says what the log shows, so it isn't a guess. */
function describe(log: RunLog | null): string {
  switch (log?.type) {
    case 'ai': {
      const calls = log.tool_calls ?? []
      const names = calls.map((call) => call.name ?? 'an unknown tool')
      return names.length > 0 ? `Using ${names.join(', ')}` : 'Wrote a message'
    }
    case 'tool': {
      const name = log.name ?? 'A tool'
      return log.failed ? `${name} failed` : `${name} finished`
    }
    case 'summary':
      return 'Summarized earlier messages'
    case 'error':
      return 'Reported an error'
    case 'cancelled':
      return 'Cancelled'
    case 'interrupted':
      return INTERRUPTED
    default:
      return "Waiting for the model's first response"
  }
}

function useNow() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(id)
  }, [])
  return now.toISOString()
}

/** For a run that hasn't ended. It polls only the newest log, so a run with a long log
 * stays cheap to follow. */
export function RunActivity({ run }: { run: Run }) {
  const { log: latest, loaded, error } = useLatestRunLog(run.id)
  const now = useNow()

  return (
    <div className="bg-muted grid min-w-0 gap-1 rounded-xl p-4 text-sm">
      {/* Not the times, which would be announced every second */}
      <p className="font-medium break-words" role="status">
        {run.status === 'cancelling'
          ? 'Cancelling'
          : run.status === 'interrupted'
            ? INTERRUPTED
            : loaded
              ? describe(latest)
              : 'Loading…'}
      </p>
      <p className="text-muted-foreground text-xs">
        Running for {formatDuration(run.started_at, now)}
        {latest && ` · Last update ${formatDuration(latest.created_at, now)} ago`}
      </p>
      {error && <ErrorAlert className="mt-2">Could not load the activity: {error}</ErrorAlert>}
    </div>
  )
}
