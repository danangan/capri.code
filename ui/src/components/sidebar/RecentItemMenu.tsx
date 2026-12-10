import { Ellipsis, Pin, PinOff, Trash2 } from 'lucide-react'
import { useId, useState } from 'react'
import { DeleteDialog } from '@/components/common/DeleteButton'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useAction } from '@/hooks/useAction'

export interface RecentItemActions {
  pinned: boolean
  onPin: () => Promise<void>
  deleteTitle: string
  deleteDescription: string
  deleteDisabledReason?: string
  onDelete: () => Promise<void>
  onDeleted: () => void
}

interface Props extends RecentItemActions {
  label: string
}

/** Shown on hover or focus in the sidebar, and always in the narrow menu, which has no hover. */
export function RecentItemMenu({
  label,
  pinned,
  onPin,
  deleteTitle,
  deleteDescription,
  deleteDisabledReason,
  onDelete,
  onDeleted,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { pending: pinning, error: pinError, run: runPin } = useAction()
  const reasonId = useId()

  async function togglePin() {
    await runPin(async () => {
      await onPin()
      setMenuOpen(false)
    })
  }

  return (
    <>
      <Popover open={menuOpen} onOpenChange={setMenuOpen}>
        <PopoverTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={`Options for ${label}`}
            title="Options"
            className="hover:bg-sidebar-accent dark:hover:bg-sidebar-accent focus-visible:opacity-100 data-[state=open]:opacity-100 md:opacity-0 md:group-hover:opacity-100"
          >
            <Ellipsis />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-56 gap-1 p-1">
          <Button
            variant="ghost"
            size="sm"
            className="justify-start"
            disabled={pinning}
            onClick={togglePin}
          >
            {pinned ? <PinOff /> : <Pin />} {pinned ? 'Unpin' : 'Pin'}
          </Button>
          {pinError && <ErrorAlert>{pinError}</ErrorAlert>}
          <Button
            variant="ghost"
            size="sm"
            className="text-destructive hover:text-destructive justify-start"
            disabled={deleteDisabledReason !== undefined}
            aria-describedby={deleteDisabledReason ? reasonId : undefined}
            onClick={() => {
              setMenuOpen(false)
              setDeleting(true)
            }}
          >
            <Trash2 /> Delete
          </Button>
          {deleteDisabledReason && (
            <p id={reasonId} className="text-muted-foreground px-2.5 pb-1 text-xs">
              {deleteDisabledReason}
            </p>
          )}
        </PopoverContent>
      </Popover>
      <DeleteDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={deleteTitle}
        description={deleteDescription}
        onDelete={onDelete}
        onDeleted={onDeleted}
      />
    </>
  )
}
