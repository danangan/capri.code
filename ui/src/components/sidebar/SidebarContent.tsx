import { ListChecks, ListPlus, MessagesSquare, Settings, Sparkles, SquarePen } from 'lucide-react'
import type { ChatSummary, Task } from '@/api'
import { StatusIcon } from '@/components/task/StatusIcon'
import { historyHref, newHref, settingsPageHref, skillsHref, type Route } from '@/hooks/useHashRoute'
import { isEnabled } from '@/lib/features'
import { SETTINGS_LABELS, SETTINGS_PAGES } from '@/lib/settings'
import { taskTitle } from '@/lib/utils'
import { RecentSection } from './RecentSection'
import { SidebarLink } from './SidebarLink'
import { SidebarMenu } from './SidebarMenu'
import { ThemeSwitcher } from './ThemeSwitcher'

interface Recent<T> {
  data: T[] | null
  error: string | null
}

export interface SidebarProps {
  route: Route
  chats: Recent<ChatSummary>
  tasks: Recent<Task>
}

/** The menu, recent chats and tasks, and theme. */
export function SidebarContent({
  route,
  chats,
  tasks,
  onNavigate,
}: SidebarProps & { onNavigate?: () => void }) {
  const newSection = 'view' in route && route.view === 'new' ? route.section : null
  const historySection = 'view' in route && route.view === 'history' ? route.section : null
  const settingsPage = route.section === 'settings' ? route.page : null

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
        <RecentSection
          section="chat"
          label="Recent chats"
          route={route}
          items={chats.data?.map((chat) => ({ id: chat.id, label: chat.title }))}
          error={chats.error}
        />
        <RecentSection
          section="task"
          label="Recent tasks"
          route={route}
          items={tasks.data?.map((task) => ({
            id: task.id,
            label: taskTitle(task),
            icon: <StatusIcon status={task.status} />,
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
