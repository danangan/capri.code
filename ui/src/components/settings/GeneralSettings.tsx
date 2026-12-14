import { getConfig } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { AboutSettings } from './AboutSettings'
import { AgentSettings } from './AgentSettings'
import { GitHubSettings } from './GitHubSettings'
import { ProvidersSettings } from './ProvidersSettings'
import { QuitWarningSettings } from './QuitWarningSettings'
import { SandboxSettings } from './SandboxSettings'
import { SettingsSections } from './SettingsSections'
import { UpdaterSettings } from './UpdaterSettings'
import { WorkerSettings } from './WorkerSettings'

/** In page order. Each is a card's title. */
const SECTIONS = ['LLM providers', 'Agent', 'GitHub', 'Updates', 'Quitting', 'Sandbox', 'Task runs', 'About']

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
          <ProvidersSettings providers={config.providers} onSaved={refresh} />
          <AgentSettings
            // Lists the new providers' models after they change
            key={config.providers.map((provider) => `${provider.name}:${provider.api_url}`).join(' ')}
            saved={config.agent}
            providersConfigured={config.providers.length > 0}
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
