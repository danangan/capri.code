import type { ChatSummary, Task } from '@/api'
import type { Section } from '@/hooks/useHashRoute'
import { taskTitle } from '@/lib/utils'

export interface PinnedItem {
  section: Section
  id: string
  label: string
  status: Task['status'] | null
  disabled: boolean
  pinnedAt: string
}

export function pinnedItems(chats: ChatSummary[], tasks: Task[]): PinnedItem[] {
  return [
    ...chats.map((chat) => ({
      section: 'chat' as const,
      id: chat.id,
      label: chat.title,
      status: null,
      disabled: false,
      pinnedAt: chat.pinned_at ?? '',
    })),
    ...tasks.map((task) => ({
      section: 'task' as const,
      id: task.id,
      label: taskTitle(task),
      status: task.status,
      disabled: task.disabled,
      pinnedAt: task.pinned_at ?? '',
    })),
  ].sort((left, right) => left.pinnedAt.localeCompare(right.pinnedAt))
}
