import { TriangleAlert } from 'lucide-react'
import { getConfig, listAgentSecrets } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
  const { data: config } = usePolling(getConfig, null)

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
      {secrets && config && !config.sandbox.enabled && <NeedsSandbox />}
      {secrets && <SecretList secrets={secrets} onDeleted={refresh} />}
    </>
  )
}

// The sandbox is where a command's environment is set, since with it off the commands
// run on the user's own computer.
function NeedsSandbox() {
  return (
    <Alert>
      <TriangleAlert />
      <AlertTitle>Secrets aren't used while the sandbox is off</AlertTitle>
      <AlertDescription>
        The agent's commands find these in the environment only in the sandbox's virtual machine.
        With the sandbox off they run on your computer, so turn it on under General to use them.
      </AlertDescription>
    </Alert>
  )
}
