import { Ellipsis, Pencil, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { deleteChat, renameChat, type Chat } from '@/api'
import { DeleteDialog } from '@/components/common/DeleteButton'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useAction } from '@/hooks/useAction'
import { DELETE_CHAT_DESCRIPTION, DELETE_CHAT_TITLE } from '@/lib/deletion'

const MAX_TITLE_CHARS = 80

interface RenameProps {
  chat: Chat
  onClose: () => void
  onRenamed: () => Promise<void>
}

/** Mount it to open it, so it starts with the current title. */
function RenameDialog({ chat, onClose, onRenamed }: RenameProps) {
  const [title, setTitle] = useState(chat.title)
  const { pending, error, run } = useAction()

  function save(e: FormEvent) {
    e.preventDefault()
    run(async () => {
      await renameChat(chat.id, title.trim())
      await onRenamed()
      onClose()
    })
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !pending && onClose()}>
      <DialogContent>
        <form className="grid gap-4" onSubmit={save}>
          <DialogHeader>
            <DialogTitle>Rename chat</DialogTitle>
          </DialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="chat-title">Title</Label>
            <Input
              id="chat-title"
              value={title}
              maxLength={MAX_TITLE_CHARS}
              onChange={(e) => setTitle(e.target.value)}
              autoFocus
            />
          </div>
          {error && <ErrorAlert>{error}</ErrorAlert>}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline" disabled={pending}>
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={pending || title.trim() === ''}>
              {pending ? 'Saving…' : 'Save'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

interface Props {
  chat: Chat
  deleteDisabledReason?: string
  onRenamed: () => Promise<void>
  onDeleted: () => void
}

export function ChatOptions({ chat, deleteDisabledReason, onRenamed, onDeleted }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)

  function choose(open: (open: boolean) => void) {
    setMenuOpen(false)
    open(true)
  }

  return (
    <>
      <Popover open={menuOpen} onOpenChange={setMenuOpen}>
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label="Chat options" title="Chat options">
            <Ellipsis />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-56 gap-1 p-1">
          <Button variant="ghost" size="sm" className="justify-start" onClick={() => choose(setRenaming)}>
            <Pencil /> Rename
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="text-destructive hover:text-destructive justify-start"
            disabled={deleteDisabledReason !== undefined}
            aria-describedby={deleteDisabledReason ? 'chat-delete-reason' : undefined}
            onClick={() => choose(setDeleting)}
          >
            <Trash2 /> Delete
          </Button>
          {deleteDisabledReason && (
            <p id="chat-delete-reason" className="text-muted-foreground px-2.5 pb-1 text-xs">
              {deleteDisabledReason}
            </p>
          )}
        </PopoverContent>
      </Popover>
      {renaming && <RenameDialog chat={chat} onClose={() => setRenaming(false)} onRenamed={onRenamed} />}
      <DeleteDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={DELETE_CHAT_TITLE}
        description={DELETE_CHAT_DESCRIPTION}
        onDelete={() => deleteChat(chat.id)}
        onDeleted={onDeleted}
      />
    </>
  )
}
