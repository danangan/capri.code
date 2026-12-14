import { PlugZap, ServerCrash } from 'lucide-react'
import type { ReactNode } from 'react'
import { getConfig, listModels, type ModelList } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { PageLayout } from '@/components/page/PageLayout'
import { Button } from '@/components/ui/button'
import { settingsPageHref } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { useAction } from '@/hooks/useAction'

interface Props {
  /** The page's title, shown when the LLM providers can't be used. */
  title: string
  /** `models` is null until the health check answers. `modelsError` is set when a refresh fails. */
  children: (models: ModelList | null, refreshModels: () => Promise<void>, modelsError: string | null) => ReactNode
}

function Blocked({
  icon,
  heading,
  children,
  actions,
}: {
  icon: ReactNode
  heading: string
  children: ReactNode
  actions: ReactNode
}) {
  return (
    <div className="m-auto grid max-w-md justify-items-center gap-4 py-10 text-center" role="alert">
      <span className="bg-muted text-muted-foreground grid size-12 place-items-center rounded-xl [&_svg]:size-6" aria-hidden>
        {icon}
      </span>
      <h2 className="text-lg font-semibold">{heading}</h2>
      <div className="text-muted-foreground grid gap-2 text-sm">{children}</div>
      <div className="flex flex-wrap justify-center gap-2">{actions}</div>
    </div>
  )
}

/** Renders the page once an LLM provider is saved in Settings. Meanwhile, the model list is
 *  fetched once as the health check, and replaces the page if no provider can be reached. */
export function LlmGate({ title, children }: Props) {
  const { data: config, error: configError } = usePolling(getConfig, null)
  const { data: models, error: modelsError, refresh } = usePolling(listModels, null)
  const retry = useAction()
  const settings = (
    <Button asChild variant="outline">
      <a href={settingsPageHref('general')}>Open settings</a>
    </Button>
  )

  // The API itself failed, not the LLM provider
  const error = configError ?? (models ? null : modelsError)
  if (error) {
    return (
      <PageLayout title={title}>
        <ErrorAlert>{error}</ErrorAlert>
      </PageLayout>
    )
  }

  // Settings come from the local API, so this blank page shows only briefly
  if (!config) return <PageLayout title={title}>{null}</PageLayout>

  if (config.providers.length === 0 || models?.problem === 'not_configured') {
    return (
      <PageLayout title={title}>
        <Blocked
          icon={<PlugZap />}
          heading="Connect an LLM provider to get started"
          actions={
            <Button asChild>
              <a href={settingsPageHref('general')}>Open settings</a>
            </Button>
          }
        >
          <p>
            Capri runs chats and tasks on OpenAI-compatible LLM providers. Add a provider's URL
            and API key in Settings.
          </p>
        </Blocked>
      </PageLayout>
    )
  }

  if (models?.problem === 'unreachable') {
    return (
      <PageLayout title={title}>
        <Blocked
          icon={<ServerCrash />}
          heading="Can't reach your LLM providers"
          actions={
            <>
              <Button disabled={retry.pending} onClick={() => retry.run(refresh)}>
                {retry.pending ? 'Trying again…' : 'Try again'}
              </Button>
              {settings}
            </>
          }
        >
          <p>
            Capri couldn't connect to the LLM providers in Settings. Check that their URLs and
            API keys are correct and that the servers are running.
          </p>
          {models.error && <p className="font-mono text-xs break-words">{models.error}</p>}
        </Blocked>
      </PageLayout>
    )
  }

  return children(models, refresh, modelsError)
}
