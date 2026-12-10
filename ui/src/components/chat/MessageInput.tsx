import { ArrowUp, Square } from 'lucide-react'
import { useState, type FormEvent, type KeyboardEvent } from 'react'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { useAction } from '@/hooks/useAction'
import { cn } from '@/lib/utils'

export type ReplyState = 'idle' | 'active' | 'stopping'

interface Props {
  onSend: (message: string) => Promise<void>
  disabled?: boolean
  onStop?: () => void
  replyState?: ReplyState
}

const SEND_HINT = 'Enter to send, Shift+Enter for a new line'

export function MessageInput({ onSend, disabled = false, onStop, replyState = 'idle' }: Props) {
  const [message, setMessage] = useState('')
  const { pending: sending, error, run } = useAction()
  const canSend = !disabled && !sending && message.trim() !== ''
  const showStop = onStop !== undefined && replyState !== 'idle'
  const stopping = replyState === 'stopping'

  async function send() {
    if (!canSend) return
    await run(async () => {
      await onSend(message.trim())
      setMessage('')
    })
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    send()
  }

  function onKeyDown(e: KeyboardEvent) {
    // Enter also confirms text in input methods, e.g. for Japanese. Safari's WebView
    // ends the composition before keydown, but still reports key code 229.
    const composing = e.nativeEvent.isComposing || e.keyCode === 229
    if (e.key !== 'Enter' || e.shiftKey || composing) return
    e.preventDefault()
    send()
  }

  const filled =
    'bg-primary text-primary-foreground hover:bg-primary/90 disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100'

  return (
    <form className="flex flex-col gap-2" onSubmit={submit}>
      {error && <ErrorAlert>{error}</ErrorAlert>}
      <div className="bg-card border-control focus-within:border-ring focus-within:ring-ring-halo grid gap-1 rounded-2xl border p-2 transition-colors focus-within:ring-3">
        <Textarea
          aria-label="Message"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={onKeyDown}
          readOnly={sending}
          placeholder="Message the agent…"
          className="max-h-48 min-h-10 resize-none border-0 bg-transparent focus-visible:ring-0"
          autoFocus
        />
        <div className="flex justify-end">
          {showStop ? (
            <Button
              type="button"
              size="icon-sm"
              className="bg-foreground text-background hover:bg-foreground/85 rounded-full disabled:opacity-60"
              disabled={stopping}
              aria-label={stopping ? 'Stopping…' : 'Stop'}
              title={stopping ? 'Stopping…' : 'Stop'}
              onClick={onStop}
            >
              <Square className="size-3.5 fill-current" />
            </Button>
          ) : (
            <Button
              type="submit"
              size="icon-sm"
              className={cn('rounded-full', filled)}
              disabled={!canSend}
              aria-label="Send"
              title={SEND_HINT}
            >
              <ArrowUp className="size-4" />
            </Button>
          )}
        </div>
      </div>
    </form>
  )
}
