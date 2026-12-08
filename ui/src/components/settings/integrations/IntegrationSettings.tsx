import { listIntegrations } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { isIntegrationEnabled } from '@/lib/features'
import { IntegrationCatalog } from './IntegrationCatalog'
import { IntegrationDetail } from './IntegrationDetail'

interface Props {
  /** Shows all of them if it's null. */
  integrationId: string | null
}

const fetchIntegrations = async () =>
  (await listIntegrations()).filter(({ id }) => isIntegrationEnabled(id))

export function IntegrationSettings({ integrationId }: Props) {
  const { data: integrations, error, refresh } = usePolling(fetchIntegrations, null)
  const integration = integrations?.find(({ id }) => id === integrationId)

  return (
    <>
      {error && <ErrorAlert>{error}</ErrorAlert>}
      {!integrations && !error && <Skeleton className="h-40" />}
      {/* So that searches and filters are kept when going back */}
      {integrations && (
        <div hidden={integrationId !== null}>
          <IntegrationCatalog integrations={integrations} />
        </div>
      )}
      {integration && (
        <IntegrationDetail key={integration.id} integration={integration} onChanged={refresh} />
      )}
      {integrations && integrationId !== null && !integration && (
        <ErrorAlert>There's no such integration.</ErrorAlert>
      )}
    </>
  )
}
