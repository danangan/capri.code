import { useState, type FormEvent } from 'react'
import { renameChat } from '@/api'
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
import { useAction } from '@/hooks/useAction'

const MAX_TITLE_CHARS = 80

interface Props {
  chat: { id: string; title: string }
  onClose: () => void
  onRenamed: () => Promise<void>
}

/** Mount it to open it, so it starts with the current title. */
export function RenameChatDialog({ chat, onClose, onRenamed }: Props) {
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
