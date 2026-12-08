import { memo } from 'react'
import type { RunLog } from '@/api'
import { cn } from '@/lib/utils'

const LABELS: Record<RunLog['type'], string> = {
  system: 'System prompt',
  human: 'Task',
  ai: 'Agent',
  tool: 'Tool result',
  summary: 'Summary of earlier messages',
  error: 'Error',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}

function Text({ children, className }: { children: string; className?: string }) {
  return (
    <pre className={cn('bg-code max-h-96 overflow-auto rounded-xl p-3 text-xs break-words whitespace-pre-wrap', className)}>
      {children}
    </pre>
  )
}

interface Props {
  log: RunLog
  /** Until the user opens or closes it. The default depends on its type. */
  expanded?: boolean
  /** P1.7: tool results keyed by call id, shown next to their call. */
  results?: Record<string, RunLog>
}

/** Memoized, since polling re-renders the list. */
export const RunLogEntry = memo(function RunLogEntry({ log, expanded, results }: Props) {
  const failed = log.type === 'error' || log.failed
  const calls = log.tool_calls ?? []
  const names = log.name ?? calls.map((call) => call.name ?? 'unknown tool').join(', ')
  return (
    <li className="py-3">
      <details open={expanded ?? (log.type === 'ai' || log.type === 'error')}>
        <summary className={cn('cursor-pointer text-sm break-words', failed && 'text-destructive')}>
          <span className="font-medium">{LABELS[log.type]}</span>
          {names && <span className="font-mono text-xs"> · {names}</span>}
          <span className="text-muted-foreground text-xs">
            {' · '}
            {new Date(log.created_at).toLocaleTimeString()}
            {log.input_tokens !== undefined && ` · ${log.input_tokens} in / ${log.output_tokens} out tokens`}
          </span>
        </summary>
        <div className="mt-2 grid gap-2">
          {log.reasoning && <Text className="text-muted-foreground italic">{log.reasoning}</Text>}
          {log.content && <Text className={cn(failed && 'bg-destructive/10 text-destructive')}>{log.content}</Text>}
          {calls.map((call, i) => {
            const result = call.id ? results?.[call.id] : undefined
            return (
              <div key={i} className="grid gap-1">
                <Text className={cn('font-mono', call.error && 'bg-destructive/10 text-destructive')}>
                  {[
                    call.name ?? 'unknown tool',
                    typeof call.args === 'string' ? call.args : JSON.stringify(call.args, null, 2),
                    call.error,
                  ]
                    .filter(Boolean)
                    .join('\n')}
                </Text>
                {result && (
                  <Text className={cn(result.failed && 'bg-destructive/10 text-destructive')}>
                    {result.content || (result.failed ? 'Failed' : 'Empty')}
                  </Text>
                )}
              </div>
            )
          })}
          {!log.reasoning && !log.content && calls.length === 0 && (
            <p className="text-muted-foreground text-xs">Empty</p>
          )}
        </div>
      </details>
    </li>
  )
})
