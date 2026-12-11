import type { Run } from '@/api'

/** The fenced block the agent reports its outcomes in, which the receipt shows parsed. */
const RESULTS_BLOCK = /```results\s*\n[\s\S]*?```/

/** The run's result without the outcomes block, or null if it reported none. */
export function runResultText(run: Run): string | null {
  if (!run.result) return null
  return run.results.length > 0 ? run.result.replace(RESULTS_BLOCK, '').trim() : run.result
}
