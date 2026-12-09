import { listAgentSecrets } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { Skeleton } from '@/components/ui/skeleton'
import { settingsPageHref } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { SecretForm } from './SecretForm'
import { SecretList } from './SecretList'

interface Props {
  /** Opens the form to add one. */
  adding: boolean
  /** The id of the secret to change. */
  editing?: string
}

export function SecretSettings({ adding, editing }: Props) {
  const { data: secrets, error, refresh } = usePolling(listAgentSecrets, null)

  async function onSaved() {
    await refresh()
    window.location.hash = settingsPageHref('secrets')
  }

  if (adding) return <SecretForm secret={null} onSaved={onSaved} />
  if (editing) {
    const secret = secrets?.find((candidate) => candidate.id === editing)
    // Until the list loads, there's nothing to show
    if (!secret) return error ? <LoadError onRetry={refresh}>{error}</LoadError> : <Skeleton className="h-48" />
    return <SecretForm key={secret.id} secret={secret} onSaved={onSaved} />
  }
  return (
    <>
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!secrets && !error && <Skeleton className="h-48" />}
      {secrets && <SecretList secrets={secrets} onDeleted={refresh} />}
    </>
  )
}
