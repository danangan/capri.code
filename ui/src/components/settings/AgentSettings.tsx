import { useState } from 'react'
import { getContextWindows, listModels, updateAgentConfig, type AgentConfig } from '@/api'
import { RemoteSelect } from '@/components/common/RemoteSelect'
import { usePolling } from '@/hooks/usePolling'
import { modelOptions } from '@/lib/models'
import { validTokens } from '@/lib/settings'
import { ContextWindowFields, type ContextWindowRow } from './ContextWindowFields'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: AgentConfig
  providersConfigured: boolean
  onSaved: () => Promise<void>
}

export function AgentSettings({ saved, providersConfigured, onSaved }: Props) {
  const [model, setModel] = useState(saved.default_model ?? '')
  const [windows, setWindows] = useState<ContextWindowRow[]>(() =>
    Object.entries(saved.context_windows).map(([name, tokens]) => ({
      model: name,
      tokens: String(tokens),
    })),
  )
  const { data: models, error, refresh } = usePolling(listModels, null)
  const detected = usePolling(getContextWindows, null)
  const listed = models?.models ?? []
  const names = model && !listed.includes(model) ? [model, ...listed] : listed

  async function save() {
    const invalid = windows.find((row) => !validTokens(row.tokens))
    if (invalid) throw new Error(`Enter a whole number of tokens for ${invalid.model}`)
    await updateAgentConfig({
      default_model: model || null,
      context_windows: Object.fromEntries(windows.map((row) => [row.model, Number(row.tokens)])),
    })
    await onSaved()
  }

  return (
    <SettingsCard
      title="Agent"
      description="The model new chats and tasks start with. While no provider lists it, they start with the first one."
      onSave={save}
      unsavedKey={JSON.stringify([model, windows])}
      disabled={!providersConfigured}
    >
      {!providersConfigured && (
        <p className="text-muted-foreground text-sm">Add a provider to choose a model.</p>
      )}
      <RemoteSelect
        id="default-model"
        label="Default model"
        value={model}
        onChange={setModel}
        options={modelOptions(names, (name) =>
          listed.includes(name) ? '' : ' (not listed)',
        )}
        placeholder={models || !providersConfigured ? 'The first listed model' : 'Loading models…'}
        searchPlaceholder="Search models…"
        error={providersConfigured ? (error ?? models?.error ?? null) : null}
        onRetry={refresh}
      />
      {providersConfigured && (
        <ContextWindowFields
          rows={windows}
          onChange={setWindows}
          models={listed}
          windows={detected.data}
          error={detected.error}
          onRetry={detected.refresh}
        />
      )}
    </SettingsCard>
  )
}
