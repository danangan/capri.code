import { useState } from 'react'
import type { RunLog } from '@/api'
import { pairRunLogs } from '@/lib/runLogs'
import { Button } from '@/components/ui/button'
import { RunLogEntry } from './RunLogEntry'

interface Props {
  logs: RunLog[]
}

/** The logs, with the buttons to expand or collapse them all. */
export function RunLogList({ logs }: Props) {
  // `count` changes each time, which also resets the ones the user opened or closed
  const [all, setAll] = useState<{ expanded?: boolean; count: number }>({ count: 0 })
  const setExpanded = (expanded: boolean) => setAll(({ count }) => ({ expanded, count: count + 1 }))
  const { rows, results } = pairRunLogs(logs)

  if (logs.length === 0) return null

  return (
    <div className="grid min-w-0 gap-2">
      <div className="flex gap-2">
        <Button variant="outline" size="sm" onClick={() => setExpanded(true)}>
          Expand all
        </Button>
        <Button variant="outline" size="sm" onClick={() => setExpanded(false)}>
          Collapse all
        </Button>
      </div>
      <ol className="bg-muted min-w-0 divide-y rounded-xl px-4">
        {rows.map((log) => (
          <RunLogEntry key={`${log.seq}:${all.count}`} log={log} expanded={all.expanded} results={results} />
        ))}
      </ol>
    </div>
  )
}
