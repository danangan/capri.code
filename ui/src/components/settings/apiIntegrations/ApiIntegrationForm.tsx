import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { createApiIntegration } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Textarea } from '@/components/ui/textarea'
import { settingsPageHref } from '@/hooks/useHashRoute'
import { SettingsCard } from '../SettingsCard'

export function ApiIntegrationForm({ onCreated }: { onCreated: () => Promise<void> }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [secret, setSecret] = useState('')

  async function save() {
    await createApiIntegration({
      name: name.trim(),
      description: description.trim(),
      auth_method: 'bearer_token',
      base_url: baseUrl.trim(),
      // Copied values often end with a line break
      secret: secret.trim(),
    })
    await onCreated()
  }

  return (
    <div className="grid gap-4">
      <Button asChild variant="ghost" size="sm" className="-ml-3 justify-self-start">
        <a href={settingsPageHref('api-integrations')}>
          <ArrowLeft /> All API integrations
        </a>
      </Button>
      <SettingsCard
        title="New API integration"
        description="The agent sees its name, description and base URL. Its secret is saved encrypted, and only sent to URLs under the base URL."
        onSave={save}
      >
        <div className="grid gap-2">
          <Label htmlFor="api-name">Name</Label>
          <Input
            id="api-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="GitLab"
            maxLength={100}
            autoComplete="off"
            autoFocus
            required
          />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="api-description">Description</Label>
          <Textarea
            id="api-description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Our GitLab: issues, merge requests and pipelines. Docs: https://docs.gitlab.com/api/"
            maxLength={2000}
            className="max-h-48"
            required
          />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="api-base-url">Base URL</Label>
          <Input
            id="api-base-url"
            type="url"
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            placeholder="https://gitlab.com/api/v4"
            autoComplete="off"
            required
          />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="api-auth-method">Authentication method</Label>
          <NativeSelect id="api-auth-method" value="bearer_token" disabled>
            <option value="bearer_token">Bearer token</option>
          </NativeSelect>
        </div>
        <div className="grid gap-2">
          <Label htmlFor="api-secret">Secret</Label>
          <Input
            id="api-secret"
            type="password"
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            autoComplete="off"
            required
          />
        </div>
      </SettingsCard>
    </div>
  )
}
