import { useState } from 'react'
import { updateGitHubConfig, type GitHubConfig } from '@/api'
import { Checkbox } from '@/components/ui/checkbox'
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
  const [signatureIDs, setSignatureIDs] = useState(saved?.signature_ids ?? true)

  async function save() {
    await updateGitHubConfig({ api_token: apiToken.trim() || undefined, signature_ids: signatureIDs })
    setApiToken('')
    await onSaved()
  }

  return (
    <SettingsCard
      title="GitHub"
      description="Gives the agent access to your repositories with a personal access token."
      unsavedKey={String(signatureIDs)}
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
      <div className="grid gap-1">
        <Label htmlFor="github-signature-ids">
          <Checkbox
            id="github-signature-ids"
            checked={signatureIDs}
            aria-describedby="github-signature-ids-help"
            onChange={(e) => setSignatureIDs(e.target.checked)}
          />
          Task/Chat info in Pull Request
        </Label>
        <p id="github-signature-ids-help" className="text-muted-foreground pl-6 text-sm">
          Every pull request Capri opens ends with <code>Authored by: Capri</code>. While this is on,
          it also names the task, run or chat the pull request came from and links to it.
        </p>
      </div>
    </SettingsCard>
  )
}
