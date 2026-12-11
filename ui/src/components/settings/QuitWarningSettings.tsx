import { useState } from 'react'
import { updateQuitWarningConfig, type QuitWarningConfig } from '@/api'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { SettingsCard } from './SettingsCard'

interface Props {
  saved: QuitWarningConfig
  onSaved: () => Promise<void>
}

export function QuitWarningSettings({ saved, onSaved }: Props) {
  const [enabled, setEnabled] = useState(!saved.disabled)

  async function save() {
    await updateQuitWarningConfig({ disabled: !enabled })
    await onSaved()
  }

  return (
    <SettingsCard
      title="Quitting"
      description="Warn before quitting while a task or a chat reply is running, since quitting interrupts it."
      unsavedKey={String(enabled)}
      onSave={save}
    >
      <div className="grid gap-1">
        <Label htmlFor="quit-warning-enabled">
          <Checkbox
            id="quit-warning-enabled"
            checked={enabled}
            aria-describedby="quit-warning-help"
            onChange={(e) => setEnabled(e.target.checked)}
          />
          Warn me before quitting
        </Label>
        <p id="quit-warning-help" className="text-muted-foreground pl-6 text-sm">
          The warning has a "Don't show me again" checkbox that turns this off.
        </p>
      </div>
    </SettingsCard>
  )
}
