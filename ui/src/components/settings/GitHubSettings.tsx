import { useState } from 'react'
import { updateGitHubConfig, type GitHubConfig } from '@/api'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { SAVED_SECRET } from './savedSecret'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: GitHubConfig | null
  onSaved: () => Promise<void>
}

export function GitHubSettings({ saved, onSaved }: Props) {
  const [apiToken, setApiToken] = useState('')

  async function save() {
    await updateGitHubConfig({ api_token: apiToken.trim() || undefined })
    setApiToken('')
    await onSaved()
  }

  return (
    <SettingsCard
      title="GitHub"
      description="Gives the agent access to your repositories with a personal access token."
      onSave={save}
    >
      <div className="grid gap-2">
        <Label htmlFor="github-api-token">Personal access token</Label>
        <Input
          id="github-api-token"
          type="password"
          autoComplete="off"
          value={apiToken}
          onChange={(e) => setApiToken(e.target.value)}
          placeholder={saved ? SAVED_SECRET : 'ghp_… or github_pat_…'}
          required={!saved}
        />
        <p className="text-muted-foreground text-sm">
          Needs the <code>repo</code> scope, or Contents, Pull requests, and Issues write access for a
          fine-grained token.
        </p>
      </div>
    </SettingsCard>
  )
}
