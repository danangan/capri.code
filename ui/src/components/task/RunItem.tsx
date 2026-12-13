import { ChevronRight } from 'lucide-react'
import { useId, useState } from 'react'
import type { Run } from '@/api'
import { RelativeTime } from '@/components/common/RelativeTime'
import { SegmentedControl } from '@/components/common/SegmentedControl'
import { StatusBadge } from '@/components/task/StatusBadge'
import { Button } from '@/components/ui/button'
import { runHref, runLogsHref } from '@/hooks/useHashRoute'
import { formatDuration } from '@/lib/duration'
import { runResultText } from '@/lib/runResults'
import { cn } from '@/lib/utils'
import { RunActivity } from './RunActivity'
import { RunFacts } from './RunFacts'
import { RunOutcome } from './RunOutcome'

type Tab = 'activity' | 'result'

interface Props {
  /** The task the run belongs to, which the run's own page and its logs return to. */
  taskId: string
  run: Run
  active: boolean
  defaultOpen: boolean
}

const firstLine = (text: string) => text.trim().split('\n', 1)[0].replace(/[*_`#]/g, '')

export function RunItem({ taskId, run, active, defaultOpen }: Props) {
  // Follows defaultOpen, such as when a newer run starts, until the user toggles it
  const [toggled, setToggled] = useState<boolean | null>(null)
  const open = toggled ?? defaultOpen
  // undefined until the user opens or closes a tab
  const [selected, setSelected] = useState<Tab | null>()
  const detailsId = useId()
  const failed = run.status === 'failed'
  const text = runResultText(run)

  const tabs: { value: Tab; label: string }[] = []
  if (active) tabs.push({ value: 'activity', label: 'Activity' })
  if (run.result) tabs.unshift({ value: 'result', label: failed ? 'Error' : 'Result' })
  const defaultTab = run.result ? 'result' : active ? 'activity' : null
  // The activity is replaced by the result when it ends
  const ended = selected === 'activity' && !active
  const tab = selected === undefined || ended ? defaultTab : selected

  return (
    <li className="bg-card min-w-0 rounded-xl border">
      <button
        type="button"
        className="hover:bg-accent/50 focus-visible:ring-ring-halo flex w-full min-w-0 items-center gap-3 rounded-xl px-4 py-3 text-left focus-visible:ring-3 focus-visible:outline-none"
        aria-expanded={open}
        aria-controls={detailsId}
        onClick={() => setToggled(!open)}
      >
        <ChevronRight
          className={cn('text-muted-foreground size-4 shrink-0 transition-transform', open && 'rotate-90')}
          aria-hidden
        />
        <StatusBadge status={run.status} />
        <span className="min-w-0 flex-1 truncate text-sm">
          {text && !open ? (
            <span className="text-muted-foreground">{firstLine(text)}</span>
          ) : (
            <span className="text-muted-foreground">
              Started <RelativeTime value={run.started_at} />
            </span>
          )}
        </span>
        <span className="text-muted-foreground shrink-0 text-xs tabular-nums">
          {run.finished_at ? formatDuration(run.started_at, run.finished_at) : 'Running'}
        </span>
      </button>
      {open && (
        <div id={detailsId} className="grid min-w-0 gap-4 border-t px-4 pt-3 pb-4">
          <RunFacts run={run} compact />
          <div className="flex flex-wrap items-center gap-2">
            {tabs.length > 0 && (
              <SegmentedControl
                label="Run details"
                options={tabs}
                value={tab}
                onChange={(clicked) => setSelected(clicked === tab ? null : clicked)}
              />
            )}
            <div className="ml-auto flex flex-wrap gap-2">
              {/* On a page of their own, so a long run's logs aren't all rendered here */}
              <Button asChild variant="outline" size="sm">
                <a href={runHref(taskId, run.id)}>Open run</a>
              </Button>
              <Button asChild variant="outline" size="sm">
                <a href={runLogsHref(taskId, run.id)}>See logs</a>
              </Button>
            </div>
          </div>
          {run.result && tab === 'result' && <RunOutcome run={run} />}
          {tab === 'activity' && <RunActivity run={run} />}
        </div>
      )}
    </li>
  )
}
