import { getCurrent, onOpenUrl } from '@tauri-apps/plugin-deep-link'
import { useEffect, useState } from 'react'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { detailHref, runOnlyHref } from '@/hooks/useHashRoute'
import { parseDeepLink, type DeepLink as Link } from '@/lib/deepLink'

/** The page a `capri://` link opens, at the hash route of the thing it names. */
function href(link: Link) {
  if (link.kind === 'task') return detailHref('task', link.id)
  if (link.kind === 'chat') return detailHref('chat', link.id)
  return runOnlyHref(link.id)
}

/** Opens the page a `capri://` link points at, whether the link started the app or came
 * while it was open, and says so when a link points at nothing Capri has. A link to an id
 * that doesn't exist, such as a deleted task's, opens its page, which reports it. */
export function DeepLink() {
  const [unknown, setUnknown] = useState<string | null>(null)

  useEffect(() => {
    function open(urls: string[]) {
      for (const url of urls) {
        const link = parseDeepLink(url)
        if (!link) {
          setUnknown(url)
          continue
        }
        window.location.hash = href(link)
      }
    }

    // Without the shell, as in a browser, there are no links to open, and no link the app
    // was started with to read once the listener is in place
    const unlisten = onOpenUrl(open).catch(() => null)
    void unlisten.then(() => getCurrent().then((urls) => urls && open(urls), () => {}))
    return () => {
      void unlisten.then((stop) => stop?.()).catch(() => {})
    }
  }, [])

  return (
    <AlertDialog open={unknown !== null} onOpenChange={(open) => !open && setUnknown(null)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Capri can&apos;t open that link</AlertDialogTitle>
          <AlertDialogDescription>
            Capri opens <code>capri://task/&lt;id&gt;</code>, <code>capri://run/&lt;id&gt;</code>{' '}
            and <code>capri://chat/&lt;id&gt;</code> links.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogAction>OK</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
