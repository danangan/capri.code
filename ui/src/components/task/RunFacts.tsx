import type { Run } from '@/api'
import { formatDuration } from '@/lib/duration'
import { modelName } from '@/lib/models'
import { formatTokens } from '@/lib/tokens'

/** What the LLM provider reported, if anything. A run it didn't report usage for has none. */
function tokenUsage(run: Run): string | null {
  if (run.input_tokens === 0 && run.output_tokens === 0) return null
  const percent = run.context_window > 0 ? Math.round((run.context_tokens / run.context_window) * 100) : null
  const used = `${formatTokens(run.input_tokens)} in · ${formatTokens(run.output_tokens)} out tokens`
  if (run.context_tokens === 0) return used
  return `${used} · Context ${formatTokens(run.context_tokens)} of ${formatTokens(run.context_window)}${percent !== null ? ` (${percent}%)` : ''}`
}

/** The run's facts, one per line, so each can be read on its own. With `compact`, as in a
 * task's run list, the ones that help compare runs share a line, and the rest are on the run's page. */
export function RunFacts({ run, compact = false }: { run: Run; compact?: boolean }) {
  const tokens = tokenUsage(run)
  if (compact) {
    // The elapsed time is already in the run's row
    const facts = [run.model ? modelName(run.model) : 'Model not recorded', tokens].filter(Boolean)
    return <p className="text-muted-foreground text-xs tabular-nums break-words">{facts.join(' · ')}</p>
  }
  return (
    <dl className="text-muted-foreground grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
      <dt>Model</dt>
      <dd className="font-mono break-all" title={run.model ?? undefined}>
        {run.model ? modelName(run.model) : 'Not recorded'}
      </dd>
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
