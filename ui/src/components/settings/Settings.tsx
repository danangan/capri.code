import { PageLayout } from '@/components/page/PageLayout'
import type { SettingsPage } from '@/hooks/useHashRoute'
import { SETTINGS_LABELS } from '@/lib/settings'
import { ApiIntegrationSettings } from './apiIntegrations/ApiIntegrationSettings'
import { GeneralSettings } from './GeneralSettings'

interface Props {
  page: SettingsPage
  adding: boolean
}

export function Settings({ page, adding }: Props) {
  return (
    <PageLayout title={SETTINGS_LABELS[page]}>
      {page === 'general' && <GeneralSettings />}
      {page === 'api-integrations' && <ApiIntegrationSettings adding={adding} />}
    </PageLayout>
  )
}
