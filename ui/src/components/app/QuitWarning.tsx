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

/** The shell's answer only has to get there; a failure leaves the shell quitting anyway. */
const invokeQuietly = (command: string) => {
  void invoke(command).catch(() => {})
}

/** The app asks before quitting while a task or a chat reply runs. */
export function QuitWarning() {
  const [open, setOpen] = useState(false)
  const [dontShowAgain, setDontShowAgain] = useState(false)

  useEffect(() => {
    const unlisten = listen('quit-warning', () => {
      invokeQuietly('ack_quit_warning')
      setDontShowAgain(false)
      setOpen(true)
    })
    // Without the shell, as in a browser, there's no one to ask
    unlisten.catch(() => {})
    return () => {
      void unlisten.then((stop) => stop()).catch(() => {})
    }
  }, [])

  function cancel() {
    setOpen(false)
    invokeQuietly('cancel_quit')
  }

  async function quit() {
    if (dontShowAgain) {
      // Quitting matters more than saving the choice, so a failure doesn't stop it
      await updateQuitWarningConfig({ disabled: true }).catch(() => {})
    }
    invokeQuietly('quit_app')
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
