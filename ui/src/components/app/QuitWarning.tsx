import { getCurrentWindow } from '@tauri-apps/api/window'
import { useEffect, useRef, useState } from 'react'
import { getConfig, getRunningStatus, updateQuitWarningConfig } from '@/api'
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

const MESSAGE =
  "Quitting the app would interrupt any ongoing task, are you sure? Don't worry though, any interrupted task will restart when the app is opened again."

// Warns before quitting while a task or chat reply is running.
export function QuitWarning() {
  const [open, setOpen] = useState(false)
  const [dontShowAgain, setDontShowAgain] = useState(false)
  const quitting = useRef(false)
  const dontShowAgainRef = useRef(false)

  useEffect(() => {
    dontShowAgainRef.current = dontShowAgain
  }, [dontShowAgain])

  useEffect(() => {
    let unlisten: (() => void) | undefined

    async function install() {
      const window = getCurrentWindow()
      unlisten = await window.onCloseRequested(async (event) => {
        if (quitting.current) return
        try {
          const [config, status] = await Promise.all([getConfig(), getRunningStatus()])
          if (!config.quit_warning.show || !status.running) return
          event.preventDefault()
          setDontShowAgain(false)
          setOpen(true)
        } catch (error) {
          // If we can't check, don't block quitting.
          console.error('Could not check running work before quitting', error)
        }
      })
    }

    void install().catch((error) => {
      // Not running in Tauri (e.g. browser dev).
      console.error('Could not install quit warning', error)
    })
    return () => {
      unlisten?.()
    }
  }, [])

  async function confirmQuit() {
    if (dontShowAgainRef.current) {
      try {
        await updateQuitWarningConfig({ show: false })
      } catch (error) {
        console.error('Could not save quit warning setting', error)
      }
    }
    quitting.current = true
    setOpen(false)
    try {
      await getCurrentWindow().destroy()
    } catch (error) {
      console.error('Could not quit the app', error)
      quitting.current = false
    }
  }

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Quit Capri?</AlertDialogTitle>
          <AlertDialogDescription>{MESSAGE}</AlertDialogDescription>
        </AlertDialogHeader>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <input
            type="checkbox"
            checked={dontShowAgain}
            onChange={(e) => setDontShowAgain(e.target.checked)}
          />
          Don't show me again
        </label>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            onClick={(e) => {
              e.preventDefault()
              void confirmQuit()
            }}
          >
            Quit
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
