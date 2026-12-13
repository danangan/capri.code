import { useState, type FormEvent, type ReactNode } from 'react'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { errorMessage } from '@/lib/errors'
import { settingsSectionId } from './SettingsSections'

interface Props {
  title: string
  description: string
  onSave: () => Promise<void>
  /** Something that buttons change. When it changes, it's no longer shown as saved. */
  unsavedKey?: string
  disabled?: boolean
  children: ReactNode
}

export function SettingsCard({
  title,
  description,
  onSave,
  unsavedKey,
  disabled = false,
  children,
}: Props) {
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [savedKey, setSavedKey] = useState(unsavedKey)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setStatus('saving')
    setError(null)
    try {
      await onSave()
      setStatus('saved')
      setSavedKey(unsavedKey)
    } catch (e) {
      setStatus('idle')
      setError(errorMessage(e))
    }
  }

  return (
    <Card id={settingsSectionId(title)} className="scroll-mt-6">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="flex flex-col gap-5" onSubmit={submit} onChange={() => setStatus('idle')}>
          {children}
          {error && (
            <ErrorAlert>{error}</ErrorAlert>
          )}
          <div className="flex items-center gap-3">
            <Button
              type="submit"
              aria-label={`Save ${title}`}
              disabled={disabled || status === 'saving'}
            >
              {status === 'saving' ? 'Saving…' : 'Save'}
            </Button>
            <span className="text-muted-foreground text-sm" role="status">
              {status === 'saved' && savedKey === unsavedKey && 'Saved'}
            </span>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
