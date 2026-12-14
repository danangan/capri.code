import { listChats, listTasks, MAX_BATCH } from '@/api'
import { Chat } from '@/components/chat/Chat'
import { ChatHistory } from '@/components/chat/ChatHistory'
import { AutoUpdater } from '@/components/app/AutoUpdater'
import { DeepLink } from '@/components/app/DeepLink'
import { QuitWarning } from '@/components/app/QuitWarning'
import { LlmGate } from '@/components/app/LlmGate'
import { NewChat } from '@/components/chat/NewChat'
import { Settings } from '@/components/settings/Settings'
import { Skills } from '@/components/skills/Skills'
import { Usage } from '@/components/usage/Usage'
import { Sidebar } from '@/components/sidebar/Sidebar'
import { useSidebarLayout } from '@/components/sidebar/useSidebarLayout'
import { CommandPalette } from '@/components/app/CommandPalette'
import { Button } from '@/components/ui/button'
import { useShortcuts } from '@/hooks/useShortcuts'
import { PanelLeftOpen } from 'lucide-react'
import { useCallback, useState } from 'react'
import { cn } from '@/lib/utils'
import { TaskDetail } from '@/components/task/TaskDetail'
import { TaskEdit } from '@/components/task/TaskEdit'
import { TaskForm } from '@/components/task/TaskForm'
import { TaskHistory } from '@/components/task/TaskHistory'
import { RunLogsPage } from '@/components/task/RunLogsPage'
import { RunPage } from '@/components/task/RunPage'
import { detailHref, newHref, useHashRoute } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { isEnabled } from '@/lib/features'

const RECENT_LIMIT = 5
const RECENT_POLL_MS = 5000
// Pinned items have their own section
const fetchRecentChats = async () => (await listChats(RECENT_LIMIT, 0, { pinned: 'false' })).items
const fetchRecentTasks = async () => (await listTasks(RECENT_LIMIT, 0, { pinned: 'false' })).items
async function fetchPinned<T>(fetchPage: (limit: number, offset: number) => Promise<{ items: T[]; total: number }>) {
  const items: T[] = []
  let total = 0
  do {
    const page = await fetchPage(MAX_BATCH, items.length)
    items.push(...page.items)
    total = page.total
  } while (items.length < total)
  return items
}

const fetchPinnedChats = () => fetchPinned((limit, offset) => listChats(limit, offset, { pinned: 'true' }))
const fetchPinnedTasks = () => fetchPinned((limit, offset) => listTasks(limit, offset, { pinned: 'true' }))

function App() {
  const route = useHashRoute()
  const sidebar = useSidebarLayout()
  const [paletteOpen, setPaletteOpen] = useState(false)
  useShortcuts({
    k: () => setPaletteOpen((open) => !open),
    n: () => (window.location.hash = newHref('chat')),
    'shift+n': () => (window.location.hash = newHref('task')),
    b: () => sidebar.setHidden(!sidebar.hidden),
  })
  const chats = usePolling(fetchRecentChats, RECENT_POLL_MS)
  const tasks = usePolling(fetchRecentTasks, RECENT_POLL_MS)
  const pinnedChats = usePolling(fetchPinnedChats, RECENT_POLL_MS)
  const pinnedTasks = usePolling(fetchPinnedTasks, RECENT_POLL_MS)

  function openChat(href: string) {
    chats.refresh()
    pinnedChats.refresh()
    window.location.hash = href
  }

  function openTask(href: string) {
    tasks.refresh()
    pinnedTasks.refresh()
    window.location.hash = href
  }

  // Stable, since pages refresh the sidebar from effects that depend on these
  const { refresh: refreshChats } = chats
  const { refresh: refreshPinnedChatList } = pinnedChats
  const { refresh: refreshTasks } = tasks
  const { refresh: refreshPinnedTaskList } = pinnedTasks
  const refreshPinnedChats = useCallback(() => {
    refreshChats()
    refreshPinnedChatList()
  }, [refreshChats, refreshPinnedChatList])
  const refreshPinnedTasks = useCallback(() => {
    refreshTasks()
    refreshPinnedTaskList()
  }, [refreshTasks, refreshPinnedTaskList])

  function renderPage() {
    if (route.section === 'skills') return isEnabled('skills') ? <Skills /> : null
    if (route.section === 'usage') return <Usage />
    if (route.section === 'settings') {
      return <Settings page={route.page} adding={route.adding} editing={route.editing} />
    }

    if (route.section === 'chat') {
      switch (route.view) {
        case 'new':
          return (
            <LlmGate key="new-chat" title="New chat">
              {(models, refreshModels, modelsError) => (
                <NewChat
                  models={models}
                  refreshModels={refreshModels}
                  modelsError={modelsError}
                  onCreated={(id) => openChat(detailHref('chat', id))}
                />
              )}
            </LlmGate>
          )
        case 'history':
          return <ChatHistory onDeleted={refreshPinnedChats} />
        case 'detail':
          return (
            <Chat
              key={route.id}
              id={route.id}
              onSent={refreshPinnedChats}
              onPinned={refreshPinnedChats}
              onDeleted={() => openChat(newHref('chat'))}
            />
          )
      }
    }

    switch (route.view) {
      case 'new':
        return (
          <LlmGate key="new-task" title="New task">
            {(models, refreshModels, modelsError) => (
              <TaskForm
                models={models}
                refreshModels={refreshModels}
                modelsError={modelsError}
                onSaved={(id) => openTask(detailHref('task', id))}
              />
            )}
          </LlmGate>
        )
      case 'history':
        return <TaskHistory onDeleted={refreshPinnedTasks} />
      case 'edit':
        return (
          <LlmGate key={`edit-${route.id}`} title="Edit task">
            {(models, refreshModels, modelsError) => (
              <TaskEdit
                models={models}
                refreshModels={refreshModels}
                modelsError={modelsError}
                id={route.id}
                onSaved={() => openTask(detailHref('task', route.id))}
                onCancel={() => openTask(detailHref('task', route.id))}
              />
            )}
          </LlmGate>
        )
      case 'run':
        return <RunPage key={route.runId} runId={route.runId} />
      case 'logs':
        return <RunLogsPage key={`${route.id}:${route.runId}`} taskId={route.id} runId={route.runId} />
      case 'detail':
        return (
          <TaskDetail
            id={route.id}
            onChanged={refreshPinnedTasks}
            onDeleted={() => openTask(newHref('task'))}
          />
        )
    }
  }

  return (
    <>
      <AutoUpdater />
      <QuitWarning />
      <DeepLink />
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:text-foreground focus:shadow-md focus:outline-none focus:ring-2 focus:ring-ring"
      >
        Skip to content
      </a>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <div
        className="bg-sidebar grid h-screen grid-cols-1 grid-rows-[auto_minmax(0,1fr)] md:grid-cols-[var(--sidebar-width)_minmax(0,1fr)] md:grid-rows-1"
        style={{ '--sidebar-width': sidebar.hidden ? '0px' : `${sidebar.width}px` } as React.CSSProperties}
      >
        <Sidebar
          hidden={sidebar.hidden}
          onResize={sidebar.setWidth}
          onHide={() => sidebar.setHidden(true)}
          route={route}
          chats={chats}
          tasks={tasks}
          pinnedChats={pinnedChats}
          pinnedTasks={pinnedTasks}
          onPinnedChatsChanged={refreshPinnedChats}
          onPinnedTasksChanged={refreshPinnedTasks}
        />
        <main
          id="main-content"
          tabIndex={-1}
          className={cn(
            'bg-background m-2 min-h-0 min-w-0 overflow-hidden rounded-2xl focus:outline-none',
            // A hidden sidebar leaves a gutter for the button that shows it
            sidebar.hidden ? 'md:ml-11' : 'md:ml-0',
          )}
        >
          {sidebar.hidden && (
            <Button
              variant="ghost"
              size="icon-sm"
              className="text-muted-foreground fixed top-4 left-2 z-10 hidden md:inline-flex"
              aria-label="Show sidebar"
              title="Show sidebar (⌘B)"
              onClick={() => sidebar.setHidden(false)}
            >
              <PanelLeftOpen />
            </Button>
          )}
          {renderPage()}
        </main>
      </div>
    </>
  )
}

export default App
