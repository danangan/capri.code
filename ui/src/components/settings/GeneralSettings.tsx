import { getConfig } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { AboutSettings } from './AboutSettings'
import { AgentSettings } from './AgentSettings'
import { GitHubSettings } from './GitHubSettings'
import { LLMSettings } from './LLMSettings'
import { QuitWarningSettings } from './QuitWarningSettings'
import { SandboxSettings } from './SandboxSettings'
import { SettingsSections } from './SettingsSections'
import { UpdaterSettings } from './UpdaterSettings'
import { WorkerSettings } from './WorkerSettings'

/** In page order. Each is a card's title. */
const SECTIONS = ['LLM server', 'Agent', 'GitHub', 'Updates', 'Quitting', 'Sandbox', 'Task runs', 'About']

export function GeneralSettings() {
  const { data: config, error, refresh } = usePolling(getConfig, null)

  return (
    <>
      {config && <SettingsSections titles={SECTIONS} />}
      {error && (
        <ErrorAlert>{error}</ErrorAlert>
      )}
      {!config && !error && [0, 1, 2].map((i) => <Skeleton key={i} className="h-64" />)}
      {config && (
        <>
          <LLMSettings saved={config.llm} onSaved={refresh} />
          <AgentSettings
            // Lists the new server's models after it changes
            key={config.llm?.api_url ?? ''}
            saved={config.agent}
            llmConfigured={config.llm !== null}
            onSaved={refresh}
          />
          <GitHubSettings saved={config.github} onSaved={refresh} />
          <UpdaterSettings saved={config.updater} onSaved={refresh} />
          <QuitWarningSettings saved={config.quit_warning} onSaved={refresh} />
          <SandboxSettings saved={config.sandbox} onSaved={refresh} />
          <WorkerSettings saved={config.worker} onSaved={refresh} />
        </>
      )}
      {/* Least often needed, so last */}
      <AboutSettings />
    </>
  )
}
