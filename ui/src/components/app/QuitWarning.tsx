import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { useEffect, useState } from 'react'
import { updateQuitWarningConfig } from '@/api'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'

/** The app asks before quitting while a task or a chat reply runs. */
export function QuitWarning() {
  const [open, setOpen] = useState(false)
  const [dontShowAgain, setDontShowAgain] = useState(false)

  useEffect(() => {
    const unlisten = listen('quit-warning', () => {
      void invoke('ack_quit_warning')
      setDontShowAgain(false)
      setOpen(true)
    })
    return () => {
      void unlisten.then((stop) => stop())
    }
  }, [])

  function cancel() {
    setOpen(false)
    void invoke('cancel_quit')
  }

  async function quit() {
    if (dontShowAgain) {
      // Quitting matters more than saving the choice, so a failure doesn't stop it
      await updateQuitWarningConfig({ disabled: true }).catch(() => {})
    }
    await invoke('quit_app')
  }

  return (
    <AlertDialog open={open} onOpenChange={(next) => !next && cancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Quit Capri?</AlertDialogTitle>
          <AlertDialogDescription>
            Quitting the app would interrupt any ongoing task. Don't worry though, any interrupted
            task will restart when the app is opened again.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <Label>
          <Checkbox
            checked={dontShowAgain}
            onChange={(event) => setDontShowAgain(event.target.checked)}
          />
          Don't show me again
        </Label>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={() => void quit()}>Quit</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
