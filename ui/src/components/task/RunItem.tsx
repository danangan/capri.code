import { ChevronRight } from 'lucide-react'
import { useId, useState } from 'react'
import type { Run } from '@/api'
import { Linkify } from '@/components/common/Linkify'
import { Markdown } from '@/components/common/Markdown'
import { RelativeTime } from '@/components/common/RelativeTime'
import { SegmentedControl } from '@/components/common/SegmentedControl'
import { StatusBadge } from '@/components/task/StatusBadge'
import { Button } from '@/components/ui/button'
import { runLogsHref } from '@/hooks/useHashRoute'
import { formatDuration } from '@/lib/duration'
import { formatTokens } from '@/lib/tokens'
import { cn } from '@/lib/utils'
import { RunActivity } from './RunActivity'
import { RunReceipt } from './RunReceipt'

type Tab = 'activity' | 'result'

interface Props {
  /** The task the run belongs to, which the logs page returns to. */
  taskId: string
  run: Run
  active: boolean
  defaultOpen: boolean
}

const firstLine = (text: string) => text.trim().split('\n', 1)[0].replace(/[*_`#]/g, '')

const RESULTS_BLOCK = /```results\s*\n[\s\S]*?```/

/** What the LLM server reported, if anything. A run it didn't report usage for has none. */
function tokenUsage(run: Run): string | null {
  if (run.input_tokens === 0 && run.output_tokens === 0) return null
  const percent = run.context_window > 0 ? Math.round((run.context_tokens / run.context_window) * 100) : null
  const used = `${formatTokens(run.input_tokens)} in · ${formatTokens(run.output_tokens)} out tokens`
  if (run.context_tokens === 0) return used
  return `${used} · Context ${formatTokens(run.context_tokens)} of ${formatTokens(run.context_window)}${percent !== null ? ` (${percent}%)` : ''}`
}

/** The run's facts, one per line, so each can be read on its own. */
function RunFacts({ run }: { run: Run }) {
  const tokens = tokenUsage(run)
  return (
    <dl className="text-muted-foreground grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
      <dt>Model</dt>
      <dd className="font-mono break-all">{run.model ?? 'Not recorded'}</dd>
      <dt>Started</dt>
      <dd>{new Date(run.started_at).toLocaleString()}</dd>
      {run.finished_at && (
        <>
          <dt>Elapsed time</dt>
          <dd className="tabular-nums">{formatDuration(run.started_at, run.finished_at)}</dd>
        </>
      )}
      <dt>Run ID</dt>
      <dd className="font-mono break-all">{run.id}</dd>
      {tokens && (
        <>
          <dt>Token usage</dt>
          <dd className="tabular-nums">{tokens}</dd>
        </>
      )}
    </dl>
  )
}

export function RunItem({ taskId, run, active, defaultOpen }: Props) {
  // Follows defaultOpen, such as when a newer run starts, until the user toggles it
  const [toggled, setToggled] = useState<boolean | null>(null)
  const open = toggled ?? defaultOpen
  // undefined until the user opens or closes a tab
  const [selected, setSelected] = useState<Tab | null>()
  const detailsId = useId()
  const failed = run.status === 'failed'
  // The receipt shows the parsed outcomes, so the raw block isn't repeated
  const text = run.result && run.results.length > 0 ? run.result.replace(RESULTS_BLOCK, '').trim() : run.result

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
          <RunFacts run={run} />
          <div className="flex flex-wrap items-center gap-2">
            {tabs.length > 0 && (
              <SegmentedControl
                label="Run details"
                options={tabs}
                value={tab}
                onChange={(clicked) => setSelected(clicked === tab ? null : clicked)}
              />
            )}
            {/* On a page of their own, so a long run's logs aren't all rendered here */}
            <Button asChild variant="outline" size="sm" className="ml-auto">
              <a href={runLogsHref(taskId, run.id)}>See logs</a>
            </Button>
          </div>
          {run.result && tab === 'result' && <RunReceipt run={run} />}
          {run.result &&
            tab === 'result' &&
            (failed ? (
              <pre className="bg-destructive/10 text-destructive rounded-xl p-4 text-sm break-words whitespace-pre-wrap">
                <Linkify text={text ?? ''} />
              </pre>
            ) : (
              <div className="bg-muted min-w-0 rounded-xl p-4">
                <Markdown text={text ?? ''} />
              </div>
            ))}
          {tab === 'activity' && <RunActivity run={run} />}
        </div>
      )}
    </li>
  )
}
