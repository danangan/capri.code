import { listApiIntegrations } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { Skeleton } from '@/components/ui/skeleton'
import { settingsPageHref } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { ApiIntegrationForm } from './ApiIntegrationForm'
import { ApiIntegrationList } from './ApiIntegrationList'

export function ApiIntegrationSettings({ adding }: { adding: boolean }) {
  const { data: integrations, error, refresh } = usePolling(listApiIntegrations, null)

  async function onCreated() {
    await refresh()
    window.location.hash = settingsPageHref('api-integrations')
  }

  if (adding) return <ApiIntegrationForm onCreated={onCreated} />
  return (
    <>
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!integrations && !error && <Skeleton className="h-48" />}
      {integrations && <ApiIntegrationList integrations={integrations} onDeleted={refresh} />}
    </>
  )
}
