import { listen } from '@tauri-apps/api/event'
import { relaunch } from '@tauri-apps/plugin-process'
import type { Update } from '@tauri-apps/plugin-updater'
import { useEffect, useState } from 'react'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { errorMessage } from '@/lib/errors'

import { checkNow, findUpdate } from './updater'

type Notice = { title: string; description: string }

export function AutoUpdater() {
  const [update, setUpdate] = useState<Update | null>(null)
  const [installing, setInstalling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)

  useEffect(() => {
    let cancelled = false
    void findUpdate().then((available) => {
      if (available && !cancelled) setUpdate(available)
    })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const unlisten = listen('check-for-updates', async () => {
      try {
        const available = await checkNow()
        if (available) {
          setNotice(null)
          setUpdate(available)
        } else {
          setNotice({ title: 'Capri is up to date', description: 'You have the latest version.' })
        }
      } catch (error) {
        setNotice({ title: 'Could not check for updates', description: errorMessage(error) })
      }
    })
    unlisten.catch(() => {})
    return () => {
      void unlisten.then((stop) => stop()).catch(() => {})
    }
  }, [])

  function dismiss() {
    if (!update || installing) return
    void update.close().catch(() => {})
    setUpdate(null)
    setError(null)
  }

  async function install() {
    if (!update) return
    setInstalling(true)
    setError(null)
    try {
      await update.downloadAndInstall()
      await relaunch()
    } catch (error) {
      setInstalling(false)
      setError(errorMessage(error))
    }
  }

  if (notice && !update) {
    return (
      <AlertDialog open onOpenChange={(open) => !open && setNotice(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{notice.title}</AlertDialogTitle>
            <AlertDialogDescription>{notice.description}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <Button onClick={() => setNotice(null)}>OK</Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    )
  }

  return (
    <AlertDialog open={update !== null} onOpenChange={(open) => !open && dismiss()}>
      <AlertDialogContent className="data-[size=default]:sm:max-w-md">
        <AlertDialogHeader>
          <AlertDialogTitle>A newer version of Capri is available</AlertDialogTitle>
          <AlertDialogDescription>
            Version {update?.version} is available. Would you like to update? Updating will restart
            capri. You can also be reminded at the next daily check.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error && <ErrorAlert>{error}</ErrorAlert>}
        <AlertDialogFooter>
          <Button variant="ghost" disabled={installing} onClick={dismiss}>
            Remind me next time
          </Button>
          <Button variant="outline" disabled={installing} onClick={dismiss}>
            Not now
          </Button>
          <Button disabled={installing} onClick={install}>
            {installing ? 'Updating…' : 'Update now'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
