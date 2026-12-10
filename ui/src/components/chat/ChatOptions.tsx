import { Ellipsis, Pencil, Pin, PinOff, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { deleteChat, pinChat, renameChat, unpinChat, type Chat } from '@/api'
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
  onRenamed: () => Promise<void>
  onDeleted: () => void
  onPinned: () => Promise<void>
}

export function ChatOptions({ chat, onRenamed, onDeleted, onPinned }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { pending: pinning, error: pinError, run: runPin } = useAction()

  function choose(open: (open: boolean) => void) {
    setMenuOpen(false)
    open(true)
  }

  function togglePin() {
    runPin(async () => {
      await (chat.pinned ? unpinChat(chat.id) : pinChat(chat.id))
      await onPinned()
      setMenuOpen(false)
    })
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
          <Button variant="ghost" size="sm" className="justify-start" disabled={pinning} onClick={togglePin}>
            {chat.pinned ? <PinOff /> : <Pin />} {chat.pinned ? 'Unpin' : 'Pin'}
          </Button>
          {pinError && <ErrorAlert className="mx-1">{pinError}</ErrorAlert>}
          <Button
            variant="ghost"
            size="sm"
            className="text-destructive hover:text-destructive justify-start"
            onClick={() => choose(setDeleting)}
          >
            <Trash2 /> Delete
          </Button>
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
