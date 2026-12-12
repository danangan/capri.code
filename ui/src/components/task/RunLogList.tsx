import type { RunLog } from '@/api'
import { pairRunLogs } from '@/lib/runLogs'
import { RunLogEntry } from './RunLogEntry'

interface Props {
  logs: RunLog[]
  /** When set, forces every entry open or closed; `resetKey` resets per-entry state. */
  expanded?: boolean
  /** Changes with each expand/collapse-all action to reset per-entry toggles. */
  resetKey: number
}

/** The run's log entries. Expand/collapse-all controls are rendered by the parent. */
export function RunLogList({ logs, expanded, resetKey }: Props) {
  const { rows, results } = pairRunLogs(logs)

  if (logs.length === 0) return null

  return (
    <ol className="bg-muted min-w-0 divide-y rounded-xl px-4">
      {rows.map((log) => (
        <RunLogEntry key={`${log.seq}:${resetKey}`} log={log} expanded={expanded} results={results} />
      ))}
    </ol>
  )
}
