import {
  ChartColumn,
  ListChecks,
  ListPlus,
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
  historyHref,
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
import { SETTINGS_LABELS, SETTINGS_PAGES } from '@/lib/settings'
import { taskTitle } from '@/lib/utils'
import { PinnedSection } from './PinnedSection'
import { pinnedItems } from './pinned'
import { RecentSection } from './RecentSection'
import { SidebarLink } from './SidebarLink'
import { SidebarMenu } from './SidebarMenu'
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

/** The menu, recent chats and tasks, and theme. */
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
  const historySection = 'view' in route && route.view === 'history' ? route.section : null
  const settingsPage = route.section === 'settings' ? route.page : null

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
        onDelete: () => deleteTask(item.id),
        onDeleted: () => deleted('task', item.id, pinnedTasks, onPinnedTasksChanged),
      },
    }
  })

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
          <SidebarLink href={historyHref('chat')} active={historySection === 'chat'}>
            <MessagesSquare /> Chats
          </SidebarLink>
          <SidebarLink href={historyHref('task')} active={historySection === 'task'}>
            <ListChecks /> Tasks
          </SidebarLink>
          {isEnabled('skills') && (
            <SidebarLink href={skillsHref} active={route.section === 'skills'}>
              <Sparkles /> Skills
            </SidebarLink>
          )}
          <SidebarLink href={usageHref} active={route.section === 'usage'}>
            <ChartColumn /> Usage
          </SidebarLink>
          <SidebarMenu
            label="Settings"
            Icon={Settings}
            links={SETTINGS_PAGES.map((page) => ({
              label: SETTINGS_LABELS[page],
              href: settingsPageHref(page),
              active: page === settingsPage,
            }))}
          />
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
          route={route}
          items={chats.data?.map((chat) => ({
            id: chat.id,
            label: chat.title,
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
            },
          }))}
          error={chats.error}
        />
        <RecentSection
          section="task"
          label="Recent tasks"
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
              onDelete: () => deleteTask(task.id),
              onDeleted: () => deleted('task', task.id, tasks, onPinnedTasksChanged),
            },
          }))}
          error={tasks.error}
        />
      </nav>
      <div className="border-sidebar-border mx-5 border-t py-3">
        <ThemeSwitcher />
      </div>
    </div>
  )
}
