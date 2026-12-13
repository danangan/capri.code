import { useState } from 'react'
import { createChat, type ModelList, type Repository } from '@/api'
import { LogoMark } from '@/components/app/Logo'
import { ModelSelect } from '@/components/common/ModelSelect'
import { RepoMultiSelect } from '@/components/common/RepoMultiSelect'
import { PageLayout } from '@/components/page/PageLayout'
import { greeting } from '@/lib/greeting'
import { startReply } from '@/lib/liveReplies'
import { MessageInput } from './MessageInput'

interface Props {
  /** From LlmGate: null until the LLM server answers */
  models: ModelList | null
  refreshModels: () => Promise<void>
  /** Set when loading or refreshing the model list fails. */
  modelsError?: string | null
  onCreated: (id: string) => void
}

export function NewChat({ models, refreshModels, modelsError = null, onCreated }: Props) {
  const [repos, setRepos] = useState<Repository[]>([])
  const [selectedModel, setSelectedModel] = useState<string | null>(null)
  const [title] = useState(() => greeting())
  const model = selectedModel ?? models?.default ?? undefined

  async function send(message: string) {
    if (!model) return
    const chat = {
      message,
      repo: repos[0]?.full_name,
      repos: repos.map((r) => r.full_name),
      base_branch: repos[0]?.default_branch,
      model,
    }
    onCreated(await startReply((signal) => createChat(chat, signal), message, 0))
  }

  return (
    <PageLayout title="New chat">
      <div className="m-auto grid w-full max-w-2xl gap-6 py-6">
        <div className="grid justify-items-center gap-3 text-center">
          <LogoMark className="size-12" />
          <p className="text-2xl font-medium">{title}</p>
        </div>
        <div className="grid gap-2">
          <MessageInput onSend={send} disabled={!model} />
          <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <RepoMultiSelect
              compact
              label="Repositories (optional)"
              value={repos}
              onChange={setRepos}
              // One line under the controls: this, or what's needed before a repository can be chosen
              hint="Choose a repository to let the agent work on it. It only pushes or opens pull requests when you ask."
            />
            <ModelSelect
              compact
              models={models}
              value={model ?? ''}
              onChange={setSelectedModel}
              error={modelsError}
              onRetry={refreshModels}
            />
          </div>
        </div>
      </div>
    </PageLayout>
  )
}
