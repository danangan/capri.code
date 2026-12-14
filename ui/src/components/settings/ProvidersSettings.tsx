import { Pencil, Plus, Server } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import {
  createProvider,
  deleteProvider,
  updateProvider,
  type Provider,
  type ProviderType,
} from '@/api'
import { DeleteButton } from '@/components/common/DeleteButton'
import { InfoHint } from '@/components/common/InfoHint'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { errorMessage } from '@/lib/errors'
import { byProviderName } from '@/lib/models'
import { DEFAULT_PROVIDER_TYPE, PROVIDER_TYPES, providerType, switchProviderType } from '@/lib/providerTypes'
import { SAVED_SECRET } from './savedSecret'
import { settingsSectionId } from './SettingsSections'

interface Props {
  providers: Provider[]
  onSaved: () => Promise<void>
}

interface Draft {
  /** The provider being edited, or null when adding one */
  editing: string | null
  type: ProviderType
  name: string
  apiUrl: string
  apiKey: string
}

export function ProvidersSettings({ providers, onSaved }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [saving, setSaving] = useState(false)
  const [justSaved, setJustSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function startAdd() {
    setError(null)
    setJustSaved(false)
    const suggested = providerType(DEFAULT_PROVIDER_TYPE)
    setDraft({ editing: null, type: suggested.value, name: suggested.name, apiUrl: suggested.apiUrl, apiKey: '' })
  }

  function startEdit(provider: Provider) {
    setError(null)
    setJustSaved(false)
    setDraft({ editing: provider.name, type: provider.type, name: provider.name, apiUrl: provider.api_url, apiKey: '' })
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!draft) return
    const apiUrl = draft.apiUrl.trim()
    const apiKey = draft.apiKey.trim()
    setSaving(true)
    setError(null)
    setJustSaved(false)
    try {
      if (draft.editing === null) {
        await createProvider({ name: draft.name.trim(), type: draft.type, api_url: apiUrl, api_key: apiKey })
      } else {
        const update = { type: draft.type, api_url: apiUrl }
        await updateProvider(draft.editing, apiKey ? { ...update, api_key: apiKey } : update)
      }
      setDraft(null)
      setJustSaved(true)
      await onSaved()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card id={settingsSectionId('LLM providers')} className="scroll-mt-6">
      <CardHeader>
        <CardTitle>LLM providers</CardTitle>
        <CardDescription>
          The LLM servers the agent can use. Their models are listed under each provider's
          label when you choose a model.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        {providers.length === 0 && draft === null && (
          <div className="grid justify-items-center gap-3 py-6 text-center">
            <span
              className="bg-muted text-muted-foreground grid size-12 place-items-center rounded-xl [&_svg]:size-6"
              aria-hidden
            >
              <Server />
            </span>
            <p className="text-muted-foreground max-w-md text-sm">
              No providers yet. Add the server that runs the agent's models.
            </p>
          </div>
        )}

        {providers.length > 0 && (
          <ul className="grid divide-y" aria-label="LLM providers">
            {[...providers].sort((a, b) => byProviderName(a.name, b.name)).map((provider) => (
              <li
                key={provider.name}
                aria-label={provider.name}
                className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0"
              >
                <div className="grid min-w-40 flex-1 gap-0.5">
                  <p className="text-sm font-medium break-words">
                    {provider.name}{' '}
                    <span className="text-muted-foreground font-normal">· {providerType(provider.type).label}</span>
                  </p>
                  <p className="text-muted-foreground font-mono text-xs break-all">{provider.api_url}</p>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label={`Edit ${provider.name}`}
                  onClick={() => startEdit(provider)}
                >
                  <Pencil /> Edit
                </Button>
                <DeleteButton
                  accessibleLabel={`Delete ${provider.name}`}
                  title={`Delete ${provider.name}?`}
                  description="This can't be undone. Its key is deleted too, and its models are no longer listed."
                  onDelete={() => deleteProvider(provider.name)}
                  onDeleted={() => {
                    if (draft?.editing === provider.name) setDraft(null)
                    void onSaved()
                  }}
                />
              </li>
            ))}
          </ul>
        )}

        {providers.length > 0 && <hr className="border-border" />}

        {draft === null ? (
          <div className="flex items-center gap-3">
            <Button type="button" variant="outline" onClick={startAdd}>
              <Plus /> Add provider
            </Button>
            <span className="text-muted-foreground text-sm" role="status">
              {justSaved && 'Saved'}
            </span>
          </div>
        ) : (
          <form
            className="grid gap-4"
            onSubmit={submit}
            onChange={() => {
              setError(null)
              setJustSaved(false)
            }}
          >
            <h3 className="text-sm font-medium">
              {draft.editing === null ? 'New provider' : `Edit ${draft.editing}`}
            </h3>
            <div className="grid gap-2">
              <Label htmlFor="provider-type">Provider</Label>
              <NativeSelect
                id="provider-type"
                value={draft.type}
                onChange={(e) => {
                  const next = switchProviderType(draft, e.target.value as ProviderType)
                  // A saved provider's name can't change, since its models carry it
                  setDraft({ ...draft, ...next, name: draft.editing ?? next.name })
                }}
                containerClassName="w-full sm:w-72"
                autoFocus
              >
                {PROVIDER_TYPES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </NativeSelect>
            </div>
            {draft.editing === null && (
              <div className="grid gap-2">
                <div className="flex items-center gap-1">
                  <Label htmlFor="provider-name">Label</Label>
                  <InfoHint label="About labels">
                    <p>
                      May be useful if you have more than one subscription from the same provider,
                      such as anthropic-work and anthropic-personal. Models are listed under it. Use
                      letters, digits, '.', '_' and '-'. It can't be changed later.
                    </p>
                  </InfoHint>
                </div>
                <Input
                  id="provider-name"
                  value={draft.name}
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  placeholder="my-provider"
                  maxLength={40}
                  autoComplete="off"
                  required
                />
              </div>
            )}
            <div className="grid gap-2">
              <Label htmlFor="provider-api-url">API URL</Label>
              <Input
                id="provider-api-url"
                type="url"
                value={draft.apiUrl}
                onChange={(e) => setDraft({ ...draft, apiUrl: e.target.value })}
                placeholder="https://llm.example.com/v1"
                autoComplete="off"
                required
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="provider-api-key">API key</Label>
              <Input
                id="provider-api-key"
                type="password"
                value={draft.apiKey}
                onChange={(e) => setDraft({ ...draft, apiKey: e.target.value })}
                placeholder={draft.editing === null ? undefined : SAVED_SECRET}
                autoComplete="off"
                required={draft.editing === null}
              />
            </div>
            {error && <ErrorAlert>{error}</ErrorAlert>}
            <div className="flex items-center gap-2">
              <Button type="submit" disabled={saving}>
                {saving ? 'Saving…' : draft.editing === null ? 'Add provider' : 'Save provider'}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setDraft(null)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
