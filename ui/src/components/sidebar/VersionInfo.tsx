import { checkHealth } from '@/api'
import { usePolling } from '@/hooks/usePolling'

/** The backend's build version, which is empty when running from source. */
export function VersionInfo() {
  const { data, error } = usePolling(checkHealth, null)

  let label = 'Checking version…'
  if (data) label = data.version ? `capri v${data.version}` : 'Development build'
  else if (error) label = 'Version unavailable'

  return (
    <p className="text-muted-foreground text-xs" title="Capri version">
      {label}
    </p>
  )
}
