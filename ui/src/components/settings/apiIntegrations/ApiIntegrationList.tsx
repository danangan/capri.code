import { Plug, Plus } from 'lucide-react'
import { deleteApiIntegration, type ApiIntegration } from '@/api'
import { DeleteButton } from '@/components/common/DeleteButton'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { newApiIntegrationHref } from '@/hooks/useHashRoute'

const INTRO =
  'The agent calls these APIs with its own HTTP requests, which usually takes fewer tokens than other tools. It never sees their secrets.'

function NewButton() {
  return (
    <Button asChild>
      <a href={newApiIntegrationHref}>
        <Plus /> New API integration
      </a>
    </Button>
  )
}

interface Props {
  integrations: ApiIntegration[]
  onDeleted: () => void
}

export function ApiIntegrationList({ integrations, onDeleted }: Props) {
  if (integrations.length === 0) {
    return (
      <div className="m-auto grid max-w-md justify-items-center gap-4 py-10 text-center">
        <span
          className="bg-muted text-muted-foreground grid size-12 place-items-center rounded-xl [&_svg]:size-6"
          aria-hidden
        >
          <Plug />
        </span>
        <h2 className="text-lg font-semibold">No API integrations yet</h2>
        <p className="text-muted-foreground text-sm">{INTRO}</p>
        <NewButton />
      </div>
    )
  }

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted-foreground max-w-prose text-sm">{INTRO}</p>
        <NewButton />
      </div>
      <Card>
        <CardContent>
          <ul className="grid divide-y" aria-label="API integrations">
            {integrations.map((integration) => (
              <li
                key={integration.id}
                aria-label={integration.name}
                className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0"
              >
                <div className="grid min-w-40 flex-1 gap-0.5">
                  <p className="text-sm font-medium break-words">{integration.name}</p>
                  <p className="text-muted-foreground line-clamp-2 text-sm break-words">
                    {integration.description}
                  </p>
                  <p className="text-muted-foreground font-mono text-xs break-all">
                    {integration.base_url} · Bearer token
                  </p>
                </div>
                <DeleteButton
                  accessibleLabel={`Delete ${integration.name}`}
                  title={`Delete ${integration.name}?`}
                  description="This can't be undone. Its secret is deleted too, and the agent can no longer call this API."
                  onDelete={() => deleteApiIntegration(integration.id)}
                  onDeleted={onDeleted}
                />
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
