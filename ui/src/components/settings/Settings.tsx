import { PageLayout } from '@/components/page/PageLayout'
import type { SettingsPage } from '@/hooks/useHashRoute'
import { SETTINGS_LABELS } from '@/lib/settings'
import { ApiIntegrationSettings } from './apiIntegrations/ApiIntegrationSettings'
import { GeneralSettings } from './GeneralSettings'
import { SecretSettings } from './secrets/SecretSettings'
import { SettingsNav } from './SettingsNav'

interface Props {
  page: SettingsPage
  adding: boolean
  /** On the Secrets page, the secret to change. */
  editing?: string
}

export function Settings({ page, adding, editing }: Props) {
  return (
    <PageLayout title={SETTINGS_LABELS[page]}>
      <SettingsNav page={page} />
      {page === 'general' && <GeneralSettings />}
      {page === 'api-integrations' && <ApiIntegrationSettings adding={adding} />}
      {page === 'secrets' && <SecretSettings adding={adding} editing={editing} />}
    </PageLayout>
  )
}
