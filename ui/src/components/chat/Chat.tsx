import { useCallback, useEffect, useRef, useState } from 'react'
import {
  confirmTool,
  getChat,
  isActive,
  listModels,
  sendMessage,
  updateChatModel,
  updateChatRepos,
  type ChatMessage as Message,
} from '@/api'
import { errorMessage } from '@/lib/errors'
import { ContextMeter } from '@/components/common/ContextMeter'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { ModelSelect } from '@/components/common/ModelSelect'
import { RepoMultiSelect } from '@/components/common/RepoMultiSelect'
import { Button } from '@/components/ui/button'
import { clearConfirmation, clearReply, startReply, stopReply, useLiveReply, type LiveReply } from '@/lib/liveReplies'
import { modelProblem } from '@/lib/models'
import { PageLayout } from '@/components/page/PageLayout'
import { Skeleton } from '@/components/ui/skeleton'
import { useAction } from '@/hooks/useAction'
import { usePolling } from '@/hooks/usePolling'
import { ChatMessage } from './ChatMessage'
import { ChatOptions } from './ChatOptions'
import { MessageInput } from './MessageInput'

const POLL_MS = 1500

/** Shown until the saved chat has them */
function liveMessages(live: LiveReply): Message[] {
  const status = live.stopped ? 'cancelling' : live.error ? 'failed' : live.done ? 'success' : 'running'
  return [
    { id: -2, role: 'user', content: live.message, status: 'success', steps: [], created_at: '' },
    { id: -1, role: 'assistant', content: live.error ?? live.content, status, steps: live.steps, created_at: '' },
  ]
}

interface Props {
  id: string
  onSent: () => void
  onDeleted: () => void
  onPinned: () => void
}

/** Use the chat ID as the key, so its state isn't kept when another chat opens. */
export function Chat({ id, onSent, onDeleted, onPinned }: Props) {
  const fetcher = useCallback(() => getChat(id), [id])
  // Replies stream, so it's only loaded again after them
  const { data: chat, error, refresh } = usePolling(fetcher, null)
  const live = useLiveReply(id)
  const modelsFetcher = useCallback(() => listModels(), [])
  const { data: models, error: modelsError, refresh: refreshModels } = usePolling(modelsFetcher, null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const { pending: savingRepos, error: reposError, run: runRepoSave } = useAction()
  const { pending: savingModel, error: modelSaveError, run: runModelSave } = useAction()
  const [confirming, setConfirming] = useState<'confirm' | 'cancel' | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)
  const confirmationId = live?.confirmation?.id
  useEffect(() => {
    setConfirmError(null)
    setConfirming(null)
  }, [confirmationId])

  useEffect(() => {
    const refresh = () => { void refreshModels() }
    window.addEventListener('focus', refresh)
    window.addEventListener('online', refresh)
    return () => {
      window.removeEventListener('focus', refresh)
      window.removeEventListener('online', refresh)
    }
  }, [refreshModels])
  const onSentRef = useRef(onSent)
  onSentRef.current = onSent

  const saved = chat !== null && live !== undefined && chat.messages.length > live.after
  const messages = [...(chat?.messages ?? []), ...(live && chat && !saved ? liveMessages(live) : [])]
  const last = messages[messages.length - 1]
  const stopping = live !== undefined && live.stopped && !saved
  const replying = (live !== undefined && !live.done) || stopping

  useEffect(() => {
    if (!live?.done || saved) return
    // Has the reply, and the title written after the first one
    refresh().then(() => onSentRef.current())
    if (!live.stopped) return
    // The server saves a stopped reply at the agent's next step
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [live?.done, live?.stopped, saved, refresh])
  useEffect(() => {
    if (saved) clearReply(id)
  }, [saved, id])
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, last?.status, live?.content.length, live?.steps.length])

  if (!chat) {
    return (
      <PageLayout>
        {error ? <ErrorAlert>{error}</ErrorAlert> : <Skeleton className="h-96" />}
      </PageLayout>
    )
  }

  async function send(message: string) {
    await startReply((signal) => sendMessage(id, message, signal), message, chat!.messages.length)
  }

  const previous = messages[messages.length - 2]
  const canRetry =
    !replying &&
    last?.role === 'assistant' &&
    (last.status === 'failed' || last.status === 'cancelled' || last.status === 'interrupted') &&
    previous?.role === 'user'

  async function answerConfirmation(confirmed: boolean) {
    if (!live?.confirmation || confirming) return
    const confirmationId = live.confirmation.id
    const action = confirmed ? 'confirm' : 'cancel'
    setConfirming(action)
    setConfirmError(null)
    try {
      await confirmTool(id, confirmationId, confirmed)
      clearConfirmation(id)
    } catch (e) {
      // The confirmation may already be gone (reply ended/stopped); refresh shows the real state.
      setConfirmError(errorMessage(e))
      void refresh()
    } finally {
      setConfirming(null)
    }
  }

  return (
    <PageLayout
      title={<span className="break-words">{chat.title}</span>}
      footer={
        <div className="mx-auto grid w-full max-w-2xl gap-2">
          {error && <ErrorAlert>Refresh failed: {error}</ErrorAlert>}
          <MessageInput
            onSend={send}
            disabled={replying || (last && isActive(last.status)) || modelProblem(models) !== null}
            onStop={() => stopReply(id)}
            replyState={stopping ? 'stopping' : replying ? 'active' : 'idle'}
          />
          <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="grid gap-1">
              <RepoMultiSelect
                compact
                label="Repositories"
                disabled={savingRepos}
                value={chat.repos.map((full_name) => ({ full_name, default_branch: chat.base_branch ?? 'main' }))}
                onChange={(repos) => {
                  void runRepoSave(async () => {
                    await updateChatRepos(
                      id,
                      repos.map((r) => r.full_name),
                      repos[0]?.default_branch,
                    )
                    await refresh()
                  })
                }}
              />
              {reposError && <ErrorAlert className="max-w-72">Could not save repositories: {reposError}</ErrorAlert>}
            </div>
            <div className="ml-auto flex items-start gap-1">
              <div className="pt-1.5">
                <ContextMeter
                  contextTokens={chat.context_tokens}
                  contextWindow={chat.context_window}
                  inputTokens={chat.input_tokens}
                  outputTokens={chat.output_tokens}
                  scope="this chat"
                />
              </div>
              <div className="grid gap-1">
                <ModelSelect
                  compact
                  models={models ?? null}
                  value={chat.model}
                  disabled={savingModel}
                  onChange={(model) => {
                    void runModelSave(async () => {
                      await updateChatModel(id, model)
                      await refresh()
                    })
                  }}
                  error={modelsError}
                  onRetry={refreshModels}
                />
                {modelSaveError && <ErrorAlert className="max-w-72">Could not save model: {modelSaveError}</ErrorAlert>}
              </div>
              <div className="pt-0.5">
                <ChatOptions
                  chat={chat}
                  onRenamed={refresh}
                  onPinned={async () => { await refresh(); onPinned() }}
                  onDeleted={onDeleted}
                />
              </div>
            </div>
          </div>
        </div>
      }
    >
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6" aria-live="polite">
        {messages.map((message) => (
          <ChatMessage
            key={message.id}
            message={message}
            onRetry={message === last && canRetry ? () => send(previous.content) : undefined}
          />
        ))}
        {live?.confirmation && !saved && (
          <div className="border-warning/40 bg-warning/5 grid gap-3 rounded-xl border p-4 text-sm">
            <div className="font-medium">Confirm action</div>
            <div className="text-muted-foreground">
              The agent wants to {live.confirmation.tool === 'create_task' ? 'create a task' : live.confirmation.tool === 'edit_task' ? 'edit a task' : `run ${live.confirmation.tool}`}.
            </div>
            <pre className="bg-muted max-h-64 overflow-auto rounded-md p-3 text-xs whitespace-pre-wrap">{JSON.stringify(live.confirmation.args, null, 2)}</pre>
            {confirmError && <ErrorAlert>{confirmError}</ErrorAlert>}
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={confirming !== null}
                onClick={() => void answerConfirmation(true)}
              >
                {confirming === 'confirm' ? 'Confirming…' : 'Confirm'}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={confirming !== null}
                onClick={() => void answerConfirmation(false)}
              >
                {confirming === 'cancel' ? 'Cancelling…' : 'Cancel'}
              </Button>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>
    </PageLayout>
  )
}
