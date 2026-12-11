import type { Run } from '@/api'
import { Linkify } from '@/components/common/Linkify'
import { Markdown } from '@/components/common/Markdown'
import { runResultText } from '@/lib/runResults'
import { RunReceipt } from './RunReceipt'

/** The result or error of a run that has ended, with the outcomes the agent reported. */
export function RunOutcome({ run }: { run: Run }) {
  const text = runResultText(run)
  if (text === null) return null
  return (
    <>
      <RunReceipt run={run} />
      {run.status === 'failed' ? (
        <pre className="bg-destructive/10 text-destructive rounded-xl p-4 text-sm break-words whitespace-pre-wrap">
          <Linkify text={text} />
        </pre>
      ) : (
        <div className="bg-muted min-w-0 rounded-xl p-4">
          <Markdown text={text} />
        </div>
      )}
    </>
  )
}
