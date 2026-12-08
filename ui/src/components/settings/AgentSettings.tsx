import { useState } from 'react'
import { listModels, updateAgentConfig, type AgentConfig } from '@/api'
import { RemoteSelect } from '@/components/common/RemoteSelect'
import { usePolling } from '@/hooks/usePolling'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: AgentConfig
  llmConfigured: boolean
  onSaved: () => Promise<void>
}

export function AgentSettings({ saved, llmConfigured, onSaved }: Props) {
  const [model, setModel] = useState(saved.default_model ?? '')
  const { data: models, error, refresh } = usePolling(listModels, null)
  const listed = models?.models ?? []
  const names = model && !listed.includes(model) ? [model, ...listed] : listed

  async function save() {
    await updateAgentConfig({ default_model: model || null })
    await onSaved()
  }

  return (
    <SettingsCard
      title="Agent"
      description="The model new chats and tasks start with. While the LLM server doesn't list it, they start with its first model."
      onSave={save}
      unsavedKey={model}
      disabled={!llmConfigured}
    >
      {!llmConfigured && (
        <p className="text-muted-foreground text-sm">Save the LLM server to choose a model.</p>
      )}
      <RemoteSelect
        id="default-model"
        label="Default model"
        value={model}
        onChange={setModel}
        options={names.map((name) => ({
          value: name,
          label: listed.includes(name) ? name : `${name} (not listed)`,
        }))}
        placeholder={models || !llmConfigured ? 'The first listed model' : 'Loading models…'}
        searchPlaceholder="Search models…"
        error={llmConfigured ? (error ?? models?.error ?? null) : null}
        onRetry={refresh}
      />
    </SettingsCard>
  )
}
