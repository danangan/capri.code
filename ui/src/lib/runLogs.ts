import type { RunLog } from '@/api'

export interface PairedRunLogs {
  /** The logs to show as rows. A tool result whose call is here is shown under it. */
  rows: RunLog[]
  /** Tool results keyed by the call they answer. */
  results: Record<string, RunLog>
}

/** Pairs each tool result with the call it answers, so it's shown under its call rather
 * than as a row of its own. A result whose call isn't among `logs`, such as one on another
 * page, stays a row so it isn't lost. */
export function pairRunLogs(logs: RunLog[]): PairedRunLogs {
  const callIds = new Set<string>()
  for (const log of logs) {
    for (const call of log.tool_calls ?? []) if (call.id) callIds.add(call.id)
  }
  const results: Record<string, RunLog> = {}
  const rows: RunLog[] = []
  for (const log of logs) {
    if (log.type === 'tool' && log.tool_call_id && callIds.has(log.tool_call_id)) {
      results[log.tool_call_id] = log
      continue
    }
    rows.push(log)
  }
  return { rows, results }
}
