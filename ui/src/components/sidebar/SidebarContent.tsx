import {
  ChartColumn,
  ListChecks,
  ListPlus,
  MessageSquare,
  MessagesSquare,
  Settings,
  Sparkles,
  SquarePen,
} from 'lucide-react'
import {
  deleteChat,
  deleteTask,
  pinChat,
  pinTask,
  unpinChat,
  unpinTask,
  type ChatSummary,
  type Task,
} from '@/api'
import { StatusIcon } from '@/components/task/StatusIcon'
import {
  editTaskHref,
  newHref,
  settingsPageHref,
  skillsHref,
  usageHref,
  type Route,
  type Section,
} from '@/hooks/useHashRoute'
import {
  DELETE_CHAT_DESCRIPTION,
  DELETE_CHAT_TITLE,
  DELETE_TASK_DESCRIPTION,
  DELETE_TASK_TITLE,
  taskDeleteDisabledReason,
} from '@/lib/deletion'
import { isEnabled } from '@/lib/features'
import { taskTitle } from '@/lib/utils'
import { PinnedSection } from './PinnedSection'
import { pinnedItems } from './pinned'
import { RecentSection } from './RecentSection'
import { SidebarLink } from './SidebarLink'
import { ThemeSwitcher } from './ThemeSwitcher'

interface Recent<T> {
  data: T[] | null
  error: string | null
  refresh: () => void
}

export interface SidebarProps {
  route: Route
  chats: Recent<ChatSummary>
  tasks: Recent<Task>
  pinnedChats: Recent<ChatSummary>
  pinnedTasks: Recent<Task>
  onPinnedChatsChanged: () => void
  onPinnedTasksChanged: () => void
}

/** The menu, pinned and recent chats and tasks, and, at the bottom, usage, settings and theme. */
export function SidebarContent({
  route,
  chats,
  tasks,
  pinnedChats,
  pinnedTasks,
  onPinnedChatsChanged,
  onPinnedTasksChanged,
  onNavigate,
}: SidebarProps & { onNavigate?: () => void }) {
  const newSection = 'view' in route && route.view === 'new' ? route.section : null

  const pinnedWithActions = pinnedItems(pinnedChats.data ?? [], pinnedTasks.data ?? []).map((item) => {
    if (item.section === 'chat') {
      return {
        ...item,
        actions: {
          pinned: true,
          onPin: async () => {
            await unpinChat(item.id)
            onPinnedChatsChanged()
          },
          deleteTitle: DELETE_CHAT_TITLE,
          deleteDescription: DELETE_CHAT_DESCRIPTION,
          onDelete: () => deleteChat(item.id),
          onDeleted: () => deleted('chat', item.id, pinnedChats, onPinnedChatsChanged),
          rename: { id: item.id, onRenamed: async () => renamedChat() },
        },
      }
    }
    const task = pinnedTasks.data?.find((task) => task.id === item.id)
    return {
      ...item,
      actions: {
        pinned: true,
        onPin: async () => {
          await unpinTask(item.id)
          onPinnedTasksChanged()
        },
        deleteTitle: DELETE_TASK_TITLE,
        deleteDescription: DELETE_TASK_DESCRIPTION,
        deleteDisabledReason: task ? taskDeleteDisabledReason(task) : undefined,
        editHref: editTaskHref(item.id),
        onDelete: () => deleteTask(item.id),
        onDeleted: () => deleted('task', item.id, pinnedTasks, onPinnedTasksChanged),
      },
    }
  })

  /** A rename shows in the recent and pinned lists, and on the chat's page at its next refresh. */
  function renamedChat() {
    chats.refresh()
    onPinnedChatsChanged()
  }

  /** Leaves the deleted item's page, if it's open. */
  function deleted(section: Section, id: string, recent: Recent<unknown>, refresh?: () => void) {
    recent.refresh()
    refresh?.()
    if (route.section === section && 'id' in route && route.id === id) {
      window.location.hash = newHref(section)
    }
  }

  return (
    <div className="text-sidebar-foreground flex h-full min-h-0 flex-col">
      <nav
        className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-3 py-2"
        aria-label="Main"
        onClick={(e) => (e.target as Element).closest('a') && onNavigate?.()}
      >
        <div className="grid gap-1">
          <SidebarLink href={newHref('chat')} active={newSection === 'chat'}>
            <SquarePen /> New chat
          </SidebarLink>
          <SidebarLink href={newHref('task')} active={newSection === 'task'}>
            <ListPlus /> New task
          </SidebarLink>
          {isEnabled('skills') && (
            <SidebarLink href={skillsHref} active={route.section === 'skills'}>
              <Sparkles /> Skills
            </SidebarLink>
          )}
        </div>
        <PinnedSection
          route={route}
          items={pinnedWithActions}
          error={pinnedChats.error ?? pinnedTasks.error}
          onReordered={() => {
            onPinnedChatsChanged()
            onPinnedTasksChanged()
          }}
        />
        <RecentSection
          section="chat"
          label="Recent chats"
          allLabel="All chats"
          AllIcon={MessagesSquare}
          route={route}
          items={chats.data?.map((chat) => ({
            id: chat.id,
            label: chat.title,
            icon: <MessageSquare className="text-muted-foreground" />,
            actions: {
              pinned: chat.pinned,
              onPin: async () => {
                await (chat.pinned ? unpinChat(chat.id) : pinChat(chat.id))
                onPinnedChatsChanged()
              },
              deleteTitle: DELETE_CHAT_TITLE,
              deleteDescription: DELETE_CHAT_DESCRIPTION,
              onDelete: () => deleteChat(chat.id),
              onDeleted: () => deleted('chat', chat.id, chats, onPinnedChatsChanged),
              rename: { id: chat.id, onRenamed: async () => renamedChat() },
            },
          }))}
          error={chats.error}
        />
        <RecentSection
          section="task"
          label="Recent tasks"
          allLabel="All tasks"
          AllIcon={ListChecks}
          route={route}
          items={tasks.data?.map((task) => ({
            id: task.id,
            label: taskTitle(task),
            icon: <StatusIcon status={task.status} disabled={task.disabled} />,
            actions: {
              pinned: task.pinned,
              onPin: async () => {
                await (task.pinned ? unpinTask(task.id) : pinTask(task.id))
                onPinnedTasksChanged()
              },
              deleteTitle: DELETE_TASK_TITLE,
              deleteDescription: DELETE_TASK_DESCRIPTION,
              deleteDisabledReason: taskDeleteDisabledReason(task),
              editHref: editTaskHref(task.id),
              onDelete: () => deleteTask(task.id),
              onDeleted: () => deleted('task', task.id, tasks, onPinnedTasksChanged),
            },
          }))}
          error={tasks.error}
        />
      </nav>
      <div
        className="border-sidebar-border mx-3 grid gap-1 border-t py-3"
        onClick={(e) => (e.target as Element).closest('a') && onNavigate?.()}
      >
        <nav className="grid gap-1" aria-label="App">
          <SidebarLink href={usageHref} active={route.section === 'usage'}>
            <ChartColumn /> Usage
          </SidebarLink>
          <SidebarLink href={settingsPageHref('general')} active={route.section === 'settings'}>
            <Settings /> Settings
          </SidebarLink>
        </nav>
        <div className="px-2 pt-1">
          <ThemeSwitcher />
        </div>
      </div>
    </div>
  )
}
