import { TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { updateSandboxConfig, type SandboxConfig } from '@/api'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: SandboxConfig
  onSaved: () => Promise<void>
}

export function SandboxSettings({ saved, onSaved }: Props) {
  const [enabled, setEnabled] = useState(saved.enabled)

  async function save() {
    await updateSandboxConfig({ enabled })
    await onSaved()
  }

  return (
    <SettingsCard
      title="Sandbox"
      description="By default, the agent works inside a sandbox: an isolated virtual machine on this computer. Changes apply to tasks and replies that haven't started yet."
      onSave={save}
    >
      <div className="grid gap-1">
        <Label htmlFor="sandbox-enabled">
          <Checkbox
            id="sandbox-enabled"
            checked={enabled}
            aria-describedby="sandbox-help"
            onChange={(e) => setEnabled(e.target.checked)}
          />
          Enable sandbox mode
        </Label>
        <p id="sandbox-help" className="text-muted-foreground pl-6 text-sm">
          Commands, installs and code from repositories run in the virtual machine, away from your
          files and keys. It takes a moment to start.
        </p>
      </div>
      {!enabled && (
        <Alert variant="destructive">
          <TriangleAlert />
          <AlertTitle>Without the sandbox, the agent runs directly on your computer</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-1 pl-4">
              <li>
                It can read, change or delete any file you can, including SSH keys, cloud
                credentials and saved tokens.
              </li>
              <li>Code from repositories, such as install scripts and tests, runs with your permissions.</li>
              <li>
                An instruction hidden in a repository, issue or web page could make it do something
                you didn't intend.
              </li>
            </ul>
            <p className="mt-2">Only turn it off for repositories and models you trust.</p>
          </AlertDescription>
        </Alert>
      )}
    </SettingsCard>
  )
}
