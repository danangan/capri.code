import { ArrowDown, ArrowUp, Ellipsis, Pencil, Pin, PinOff, Trash2 } from 'lucide-react'
import { useId, useState } from 'react'
import { RenameChatDialog } from '@/components/chat/RenameChatDialog'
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
  /** A chat can be renamed here; the rename dialog calls this once it's saved. */
  rename?: { id: string; onRenamed: () => Promise<void> }
  /** A task's title is changed on its edit page. */
  editHref?: string
  /** Only pinned items move, and only where there's room to. */
  onMoveUp?: () => void
  onMoveDown?: () => void
}

interface Props extends RecentItemActions {
  label: string
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** Shown on hover or focus in the sidebar, and always in the narrow menu, which has no hover.
 * Right-clicking the row opens it too. */
export function RecentItemMenu({
  label,
  open,
  onOpenChange,
  pinned,
  onPin,
  deleteTitle,
  deleteDescription,
  deleteDisabledReason,
  onDelete,
  onDeleted,
  rename,
  editHref,
  onMoveUp,
  onMoveDown,
}: Props) {
  const [deleting, setDeleting] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const { pending: pinning, error: pinError, run: runPin } = useAction()
  const reasonId = useId()

  async function togglePin() {
    await runPin(async () => {
      await onPin()
      onOpenChange(false)
    })
  }

  function then(action: () => void) {
    return () => {
      onOpenChange(false)
      action()
    }
  }

  return (
    <>
      <Popover open={open} onOpenChange={onOpenChange}>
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
          {rename && (
            <Button variant="ghost" size="sm" className="justify-start" onClick={then(() => setRenaming(true))}>
              <Pencil /> Rename
            </Button>
          )}
          {editHref && (
            <Button asChild variant="ghost" size="sm" className="justify-start">
              <a href={editHref} onClick={() => onOpenChange(false)}>
                <Pencil /> Edit
              </a>
            </Button>
          )}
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
          {onMoveUp && (
            <Button variant="ghost" size="sm" className="justify-start" onClick={then(onMoveUp)}>
              <ArrowUp /> Move up
            </Button>
          )}
          {onMoveDown && (
            <Button variant="ghost" size="sm" className="justify-start" onClick={then(onMoveDown)}>
              <ArrowDown /> Move down
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            className="text-destructive hover:text-destructive justify-start"
            disabled={deleteDisabledReason !== undefined}
            aria-describedby={deleteDisabledReason ? reasonId : undefined}
            onClick={then(() => setDeleting(true))}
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
      {renaming && rename && (
        <RenameChatDialog
          chat={{ id: rename.id, title: label }}
          onClose={() => setRenaming(false)}
          onRenamed={rename.onRenamed}
        />
      )}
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
