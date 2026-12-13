import { checkHealth } from '@/api'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { usePolling } from '@/hooks/usePolling'
import { settingsSectionId } from './SettingsSections'

/** The backend's build version, which is empty when running from source. */
export function AboutSettings() {
  const { data, error } = usePolling(checkHealth, null)

  let version = 'Checking…'
  if (data) version = data.version ? `v${data.version}` : 'Development build'
  else if (error) version = 'Unavailable'

  return (
    <Card id={settingsSectionId('About')} className="scroll-mt-6">
      <CardHeader>
        <CardTitle>About</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 text-sm">
          <dt className="text-muted-foreground">Version</dt>
          <dd>{version}</dd>
        </dl>
      </CardContent>
    </Card>
  )
}
