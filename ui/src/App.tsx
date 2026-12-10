import { listChats, listTasks } from '@/api'
import { Chat } from '@/components/chat/Chat'
import { ChatHistory } from '@/components/chat/ChatHistory'
import { AutoUpdater } from '@/components/app/AutoUpdater'
import { LlmGate } from '@/components/app/LlmGate'
import { NewChat } from '@/components/chat/NewChat'
import { Settings } from '@/components/settings/Settings'
import { Skills } from '@/components/skills/Skills'
import { Usage } from '@/components/usage/Usage'
import { Sidebar } from '@/components/sidebar/Sidebar'
import { TaskDetail } from '@/components/task/TaskDetail'
import { TaskEdit } from '@/components/task/TaskEdit'
import { TaskForm } from '@/components/task/TaskForm'
import { TaskHistory } from '@/components/task/TaskHistory'
import { RunLogsPage } from '@/components/task/RunLogsPage'
import { detailHref, newHref, useHashRoute } from '@/hooks/useHashRoute'
import { usePolling } from '@/hooks/usePolling'
import { isEnabled } from '@/lib/features'

const RECENT_LIMIT = 5
const RECENT_POLL_MS = 5000
const fetchRecentChats = async () => (await listChats(RECENT_LIMIT, 0)).items
const fetchRecentTasks = async () => (await listTasks(RECENT_LIMIT, 0)).items

function App() {
  const route = useHashRoute()
  const chats = usePolling(fetchRecentChats, RECENT_POLL_MS)
  const tasks = usePolling(fetchRecentTasks, RECENT_POLL_MS)

  function openChat(href: string) {
    chats.refresh()
    window.location.hash = href
  }

  function openTask(href: string) {
    tasks.refresh()
    window.location.hash = href
  }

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
              {(models, refreshModels) => (
                <NewChat
                  models={models}
                  refreshModels={refreshModels}
                  onCreated={(id) => openChat(detailHref('chat', id))}
                />
              )}
            </LlmGate>
          )
        case 'history':
          return <ChatHistory onDeleted={chats.refresh} />
        case 'detail':
          return (
            <Chat
              key={route.id}
              id={route.id}
              onSent={chats.refresh}
              onDeleted={() => openChat(newHref('chat'))}
            />
          )
      }
    }

    switch (route.view) {
      case 'new':
        return (
          <LlmGate key="new-task" title="New task">
            {(models, refreshModels) => (
              <TaskForm
                models={models}
                refreshModels={refreshModels}
                onSaved={(id) => openTask(detailHref('task', id))}
              />
            )}
          </LlmGate>
        )
      case 'history':
        return <TaskHistory onDeleted={tasks.refresh} />
      case 'edit':
        return (
          <LlmGate key={`edit-${route.id}`} title="Edit task">
            {(models, refreshModels) => (
              <TaskEdit
                models={models}
                refreshModels={refreshModels}
                id={route.id}
                onSaved={() => openTask(detailHref('task', route.id))}
                onCancel={() => openTask(detailHref('task', route.id))}
              />
            )}
          </LlmGate>
        )
      case 'logs':
        return <RunLogsPage key={`${route.id}:${route.runId}`} taskId={route.id} runId={route.runId} />
      case 'detail':
        return (
          <TaskDetail
            id={route.id}
            onChanged={tasks.refresh}
            onDeleted={() => openTask(newHref('task'))}
          />
        )
    }
  }

  return (
    <>
      <AutoUpdater />
      <div className="bg-sidebar grid h-screen grid-cols-1 grid-rows-[auto_minmax(0,1fr)] md:grid-cols-[260px_minmax(0,1fr)] md:grid-rows-1">
        <Sidebar route={route} chats={chats} tasks={tasks} />
        <main className="bg-background m-2 min-h-0 min-w-0 overflow-hidden rounded-2xl md:ml-0">
          {renderPage()}
        </main>
      </div>
    </>
  )
}

export default App
