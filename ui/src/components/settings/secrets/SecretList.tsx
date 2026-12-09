import { KeyRound, Pencil, Plus } from 'lucide-react'
import { deleteAgentSecret, type AgentSecret } from '@/api'
import { DeleteButton } from '@/components/common/DeleteButton'
import { RelativeTime } from '@/components/common/RelativeTime'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { editAgentSecretHref, newAgentSecretHref } from '@/hooks/useHashRoute'

const INTRO =
  "The agent's commands find these as environment variables, so you never paste a key into a task. It sees each name and what it's for, but not its value."

function NewButton() {
  return (
    <Button asChild>
      <a href={newAgentSecretHref}>
        <Plus /> New secret
      </a>
    </Button>
  )
}

interface Props {
  secrets: AgentSecret[]
  onDeleted: () => void
}

export function SecretList({ secrets, onDeleted }: Props) {
  if (secrets.length === 0) {
    return (
      <div className="m-auto grid max-w-md justify-items-center gap-4 py-10 text-center">
        <span
          className="bg-muted text-muted-foreground grid size-12 place-items-center rounded-xl [&_svg]:size-6"
          aria-hidden
        >
          <KeyRound />
        </span>
        <h2 className="text-lg font-semibold">No secrets yet</h2>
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
          <ul className="grid divide-y" aria-label="Secrets">
            {secrets.map((secret) => (
              <li
                key={secret.id}
                aria-label={secret.name}
                className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0"
              >
                <div className="grid min-w-40 flex-1 gap-0.5">
                  <p className="font-mono text-sm font-medium break-all">{secret.name}</p>
                  <p className="text-muted-foreground line-clamp-2 text-sm break-words">
                    {secret.description}
                  </p>
                  <p className="text-muted-foreground text-xs">
                    Saved <RelativeTime value={secret.updated_at} />
                  </p>
                </div>
                <Button asChild variant="ghost" size="sm">
                  <a href={editAgentSecretHref(secret.id)} aria-label={`Edit ${secret.name}`}>
                    <Pencil /> Edit
                  </a>
                </Button>
                <DeleteButton
                  accessibleLabel={`Delete ${secret.name}`}
                  title={`Delete ${secret.name}?`}
                  description="This can't be undone. The saved value is deleted too, so the agent's commands stop finding it."
                  onDelete={() => deleteAgentSecret(secret.id)}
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
