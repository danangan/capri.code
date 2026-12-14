import type { Run } from '@/api'
import { Linkify } from '@/components/common/Linkify'
import { Markdown } from '@/components/common/Markdown'
import { SettingsLink } from '@/components/common/SettingsLink'
import { isLlmServerError } from '@/lib/llmError'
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
        <>
          <pre className="bg-destructive/10 text-destructive rounded-xl p-4 text-sm break-words whitespace-pre-wrap">
            <Linkify text={text} />
          </pre>
          {isLlmServerError(text) && (
            <p className="text-muted-foreground text-sm">
              The LLM provider refused or couldn't be reached. Check its URL and key, and the task's model.{' '}
              <SettingsLink />
            </p>
          )}
        </>
      ) : (
        <div className="bg-muted min-w-0 rounded-xl p-4">
          <Markdown text={text} />
        </div>
      )}
    </>
  )
}
