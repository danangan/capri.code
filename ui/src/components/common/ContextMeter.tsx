import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { formatTokens, SUMMARIZE_AT } from '@/lib/tokens'
import { cn } from '@/lib/utils'

interface Props {
  /** The conversation's size at the last model call. 0 if the LLM provider didn't report it. */
  contextTokens: number
  contextWindow: number
  inputTokens: number
  outputTokens: number
  /** What the totals are for, such as "this chat". */
  scope: string
}

const RADIUS = 6
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

/** How full the context window is, with the tokens used so far in a popover. */
export function ContextMeter({ contextTokens, contextWindow, inputTokens, outputTokens, scope }: Props) {
  const fraction = contextWindow > 0 ? Math.min(contextTokens / contextWindow, 1) : 0
  const percent = Math.round(fraction * 100)
  const reported = contextTokens > 0
  const label = reported ? `Context ${percent}% full` : 'Context usage'

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="xs" className="text-muted-foreground tabular-nums" aria-label={label}>
          <svg viewBox="0 0 16 16" className="size-3.5 -rotate-90" aria-hidden>
            <circle cx="8" cy="8" r={RADIUS} fill="none" stroke="currentColor" strokeOpacity={0.25} strokeWidth={2.5} />
            <circle
              cx="8"
              cy="8"
              r={RADIUS}
              fill="none"
              stroke="currentColor"
              strokeWidth={2.5}
              strokeDasharray={`${fraction * CIRCUMFERENCE} ${CIRCUMFERENCE}`}
              className={cn(fraction >= SUMMARIZE_AT && 'text-warning')}
            />
          </svg>
          {reported ? `${percent}%` : '–'}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-72 gap-2 text-sm">
        <p className="font-medium">Context window</p>
        {reported ? (
          <p className="tabular-nums">
            {contextTokens.toLocaleString()} of {contextWindow.toLocaleString()} tokens ({percent}%)
          </p>
        ) : (
          <p className="text-muted-foreground">Not known yet. It shows after the next reply, if the LLM provider reports usage.</p>
        )}
        <p className="text-muted-foreground text-xs">
          Older messages are summarized once the conversation passes {SUMMARIZE_AT * 100}% of the window.
        </p>
        <p className="border-t pt-2 font-medium">Tokens used in {scope}</p>
        <p className="tabular-nums">
          {formatTokens(inputTokens)} in · {formatTokens(outputTokens)} out
        </p>
      </PopoverContent>
    </Popover>
  )
}
