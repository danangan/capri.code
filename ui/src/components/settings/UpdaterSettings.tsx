import { useState } from 'react'
import { updateUpdaterConfig, type UpdaterConfig } from '@/api'
import { setUpdatesEnabled } from '@/components/app/updater'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: UpdaterConfig
  onSaved: () => Promise<void>
}

export function UpdaterSettings({ saved, onSaved }: Props) {
  const [enabled, setEnabled] = useState(saved.enabled)

  async function save() {
    await updateUpdaterConfig({ enabled })
    setUpdatesEnabled(enabled)
    await onSaved()
  }

  return (
    <SettingsCard
      title="Updates"
      description="Check for a new version once a day when capri opens. Updates are installed only when you choose Update now."
      unsavedKey={String(enabled)}
      onSave={save}
    >
      <div className="grid gap-1">
        <Label htmlFor="updates-enabled">
          <Checkbox
            id="updates-enabled"
            checked={enabled}
            aria-describedby="updates-help"
            onChange={(e) => setEnabled(e.target.checked)}
          />
          Check for updates automatically
        </Label>
        <p id="updates-help" className="text-muted-foreground pl-6 text-sm">
          Turn this off to stop capri's daily update checks.
        </p>
      </div>
    </SettingsCard>
  )
}
