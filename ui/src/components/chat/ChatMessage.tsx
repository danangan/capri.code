import { Check, ChevronRight, Copy, RotateCcw } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { isActive, type ChatMessage as Message } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Linkify } from '@/components/common/Linkify'
import { LoadingDots } from '@/components/common/LoadingDots'
import { Markdown } from '@/components/common/Markdown'
import { Button } from '@/components/ui/button'
import { useAction } from '@/hooks/useAction'
import { useCopy } from '@/hooks/useCopy'

function Steps({ steps, active }: { steps: string[]; active: boolean }) {
  const listRef = useRef<HTMLOListElement>(null)

  useEffect(() => {
    if (active) listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
  }, [active, steps.length])

  if (steps.length === 0) return null
  return (
    <details className="group min-w-0 text-xs">
      <summary className="text-muted-foreground flex min-w-0 cursor-pointer list-none items-center gap-1.5 [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-3.5 shrink-0 transition-transform group-open:rotate-90" />
        <span className="shrink-0">
          {steps.length} {steps.length === 1 ? 'step' : 'steps'}
        </span>
        {active && <span className="min-w-0 truncate font-mono">{steps[steps.length - 1]}</span>}
      </summary>
      <ol
        ref={listRef}
        className="bg-muted/60 mt-2 grid max-h-64 gap-1.5 overflow-y-auto rounded-lg border p-3 font-mono"
      >
        {steps.map((step, i) => {
          const [tool, ...args] = step.split(' ')
          return (
            <li key={i} className="whitespace-pre-wrap [overflow-wrap:anywhere]">
              <span className="text-foreground font-semibold">{tool}</span>
              {args.length > 0 && ` ${args.join(' ')}`}
            </li>
          )
        })}
      </ol>
    </details>
  )
}

function CopyButton({ text }: { text: string }) {
  const { copied, error, copy } = useCopy()

  return (
    <>
      <Button
        variant="ghost"
        size="xs"
        className="text-muted-foreground"
        aria-label={copied ? 'Copied' : 'Copy reply'}
        onClick={() => copy(text)}
      >
        {copied ? <Check /> : <Copy />}
        {copied ? 'Copied' : 'Copy'}
      </Button>
      {error && (
        <span className="text-destructive text-xs" role="alert">
          Couldn't copy: {error}
        </span>
      )}
    </>
  )
}

function RetryButton({ onRetry }: { onRetry: () => Promise<void> }) {
  const { pending, error, run } = useAction()
  return (
    <>
      <Button variant="ghost" size="xs" className="text-muted-foreground" disabled={pending} onClick={() => run(onRetry)}>
        <RotateCcw /> {pending ? 'Retrying…' : 'Retry'}
      </Button>
      {error && <ErrorAlert>{error}</ErrorAlert>}
    </>
  )
}

interface Props {
  message: Message
  /** Only given for the last reply, if it can be retried. */
  onRetry?: () => Promise<void>
}

export function ChatMessage({ message, onRetry }: Props) {
  const active = isActive(message.status)
  const failed = message.status === 'failed'
  const copyable = message.status === 'success' && message.content !== ''

  if (message.role === 'user') {
    return (
      <div className="bg-muted max-w-[85%] self-end rounded-2xl px-4 py-3 text-sm break-words whitespace-pre-wrap">
        {message.content}
      </div>
    )
  }

  return (
    <div className="grid w-full min-w-0 gap-2">
      <Steps steps={message.steps} active={active} />
      {active && message.content ? (
        <Markdown text={message.content} />
      ) : active ? (
        <p className="text-muted-foreground text-sm" role="status">
          <LoadingDots
            label={message.status === 'pending' ? 'Waiting' : message.status === 'cancelling' ? 'Stopping' : 'Working'}
          />
        </p>
      ) : message.status === 'interrupted' ? (
        <div className="bg-warning/10 text-warning justify-self-start rounded-2xl px-4 py-3 text-sm" role="status">
          The agent was interrupted before it finished.
        </div>
      ) : failed ? (
        <div className="bg-destructive/10 text-destructive justify-self-start rounded-2xl px-4 py-3 text-sm break-words whitespace-pre-wrap">
          {message.content ? <Linkify text={message.content} /> : 'No reply'}
        </div>
      ) : (
        <Markdown text={message.content || 'No reply'} />
      )}
      {(copyable || onRetry) && (
        <div className="-ml-2 flex flex-wrap items-center gap-1">
          {copyable && <CopyButton text={message.content} />}
          {onRetry && <RetryButton onRetry={onRetry} />}
        </div>
      )}
    </div>
  )
}
