import { ArrowLeft } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { createAgentSecret, updateAgentSecret, type AgentSecret } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useAction } from '@/hooks/useAction'
import { settingsPageHref } from '@/hooks/useHashRoute'
import { SAVED_SECRET } from '../savedSecret'

interface Props {
  /** The saved secret to change, or null for a new one. */
  secret: AgentSecret | null
  onSaved: () => Promise<void>
}

export function SecretForm({ secret, onSaved }: Props) {
  const [name, setName] = useState(secret?.name ?? '')
  const [description, setDescription] = useState(secret?.description ?? '')
  const [value, setValue] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const { pending, error, run, clearError } = useAction()

  async function save() {
    const update = { name: name.trim(), description: description.trim() }
    // Copied values often end with a line break
    const secretValue = value.trim()
    await run(async () => {
      if (secret) {
        // Without a value, the saved one is kept
        await updateAgentSecret(secret.id, secretValue === '' ? update : { ...update, value: secretValue })
      } else {
        await createAgentSecret({ ...update, value: secretValue })
      }
      await onSaved()
    })
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    const invalid = invalidSecret({ name, description, value, savedValue: secret !== null })
    setProblem(invalid)
    if (invalid) return
    save()
  }

  return (
    <div className="grid gap-4">
      <Button asChild variant="ghost" size="sm" className="-ml-3 justify-self-start">
        <a href={settingsPageHref('secrets')}>
          <ArrowLeft /> All secrets
        </a>
      </Button>
      <div className="bg-card grid gap-5 rounded-xl border p-5">
        <div className="grid gap-1">
          <h2 className="text-base font-medium">{secret ? `Edit ${secret.name}` : 'New secret'}</h2>
          <p className="text-muted-foreground text-sm">
            The agent&apos;s commands find it as an environment variable, so you add it once instead of
            pasting it into a task. Its value is saved encrypted, and it&apos;s never shown again.
          </p>
        </div>
        <form className="grid gap-5" onSubmit={submit} onChange={() => (setProblem(null), clearError())}>
          <div className="grid gap-2">
            <Label htmlFor="secret-name">Name</Label>
            <Input
              id="secret-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="OPENAI_API_KEY"
              maxLength={128}
              autoComplete="off"
              spellCheck={false}
              autoFocus={!secret}
              aria-invalid={problem?.startsWith('The name') || undefined}
            />
            <p className="text-muted-foreground text-sm">
              An environment variable&apos;s name, so a command reads it with <code>$NAME</code>.
            </p>
          </div>
          <div className="grid gap-2">
            <Label htmlFor="secret-description">Description</Label>
            <Textarea
              id="secret-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="The OpenAI key the evals run with"
              maxLength={500}
              className="max-h-48"
            />
            <p className="text-muted-foreground text-sm">
              What it&apos;s for, so you remember which command needs it. The agent sees this, but never
              the value.
            </p>
          </div>
          <div className="grid gap-2">
            <Label htmlFor="secret-value">Value</Label>
            <Input
              id="secret-value"
              type="password"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={secret ? SAVED_SECRET : undefined}
              autoComplete="off"
            />
            {secret && (
              <p className="text-muted-foreground text-sm">Leave it empty to keep the saved value.</p>
            )}
          </div>
          {(problem || error) && <ErrorAlert>{problem ?? error}</ErrorAlert>}
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={pending}>
              {pending ? 'Saving…' : 'Save'}
            </Button>
            <Button asChild variant="ghost">
              <a href={settingsPageHref('secrets')}>Cancel</a>
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}

/** What's missing in the form, or null. A saved secret keeps its value, so it can be empty. */
function invalidSecret({
  name,
  description,
  value,
  savedValue,
}: {
  name: string
  description: string
  value: string
  savedValue: boolean
}): string | null {
  const trimmed = name.trim()
  if (trimmed === '') return 'Enter the environment variable’s name, such as OPENAI_API_KEY'
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(trimmed)) {
    return 'The name must be an environment variable’s name: letters, digits and underscores, not starting with a digit'
  }
  if (description.trim() === '') return 'Enter what the secret is for'
  if (!savedValue && value.trim() === '') return 'Enter the value'
  return null
}
