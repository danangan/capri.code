import { Ellipsis, Pencil, Pin, PinOff, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { deleteChat, pinChat, unpinChat, type Chat } from '@/api'
import { DeleteDialog } from '@/components/common/DeleteButton'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useAction } from '@/hooks/useAction'
import { DELETE_CHAT_DESCRIPTION, DELETE_CHAT_TITLE } from '@/lib/deletion'
import { RenameChatDialog } from './RenameChatDialog'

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
      {renaming && (
        <RenameChatDialog chat={chat} onClose={() => setRenaming(false)} onRenamed={onRenamed} />
      )}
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
