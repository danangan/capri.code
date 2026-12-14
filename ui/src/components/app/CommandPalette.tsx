import {
  ChartColumn,
  ListChecks,
  ListPlus,
  MessageSquare,
  MessagesSquare,
  Settings,
  Sparkles,
  SquarePen,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { listChats, listTasks, type ChatSummary, type Task } from '@/api'
import { StatusIcon } from '@/components/task/StatusIcon'
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from '@/components/ui/command'
import { useDebounced } from '@/hooks/useDebounced'
import {
  detailHref,
  historyHref,
  newHref,
  settingsPageHref,
  skillsHref,
  usageHref,
} from '@/hooks/useHashRoute'
import { isEnabled } from '@/lib/features'
import { taskTitle } from '@/lib/utils'

const SEARCH_DELAY_MS = 200
const RESULTS = 6

interface Page {
  label: string
  href: string
  Icon: LucideIcon
  shortcut?: string
}

const PAGES: Page[] = [
  { label: 'New chat', href: newHref('chat'), Icon: SquarePen, shortcut: '⌘N' },
  { label: 'New task', href: newHref('task'), Icon: ListPlus, shortcut: '⇧⌘N' },
  { label: 'All chats', href: historyHref('chat'), Icon: MessagesSquare },
  { label: 'All tasks', href: historyHref('task'), Icon: ListChecks },
  ...(isEnabled('skills') ? [{ label: 'Skills', href: skillsHref, Icon: Sparkles }] : []),
  { label: 'Usage', href: usageHref, Icon: ChartColumn },
  { label: 'Settings', href: settingsPageHref('general'), Icon: Settings },
]

interface Results {
  query: string
  chats: ChatSummary[]
  tasks: Task[]
}

/** Chats and tasks matching the search, newest first, or the latest ones without a search. */
function useResults(open: boolean, query: string) {
  const [results, setResults] = useState<Results | null>(null)
  useEffect(() => {
    if (!open) return
    let cancelled = false
    Promise.all([listChats(RESULTS, 0, { search: query }), listTasks(RESULTS, 0, { search: query })])
      .then(([chats, tasks]) => {
        if (!cancelled) setResults({ query, chats: chats.items, tasks: tasks.items })
      })
      // The pages are still listed; a failed search only leaves out chats and tasks
      .catch(() => !cancelled && setResults({ query, chats: [], tasks: [] }))
    return () => {
      cancelled = true
    }
  }, [open, query])
  return results
}

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** ⌘K: jump to any page, chat or task. */
export function CommandPalette({ open, onOpenChange }: Props) {
  const [text, setText] = useState('')
  const query = useDebounced(text.trim(), SEARCH_DELAY_MS)
  const results = useResults(open, query)
  const pages = PAGES.filter((page) => page.label.toLowerCase().includes(text.trim().toLowerCase()))

  function go(href: string) {
    onOpenChange(false)
    setText('')
    window.location.hash = href
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setText('')
        onOpenChange(next)
      }}
      title="Go to"
      description="Search pages, chats and tasks"
    >
      {/* The API searches chats and tasks, so the list isn't filtered again here */}
      {/* cmdk names its input after this label, over any aria-label on the input */}
      <Command shouldFilter={false} label="Search pages, chats and tasks">
        <CommandInput
          placeholder="Search pages, chats and tasks…"
          value={text}
          onValueChange={setText}
        />
        <CommandList>
          <CommandEmpty>{results ? 'Nothing matches.' : 'Searching…'}</CommandEmpty>
          {pages.length > 0 && (
            <CommandGroup heading="Pages">
              {pages.map(({ label, href, Icon, shortcut }) => (
                <CommandItem key={href} value={`page ${href}`} onSelect={() => go(href)}>
                  <Icon /> {label}
                  {shortcut && <CommandShortcut>{shortcut}</CommandShortcut>}
                </CommandItem>
              ))}
            </CommandGroup>
          )}
          {results && results.chats.length > 0 && (
            <CommandGroup heading={results.query ? 'Chats' : 'Recent chats'}>
              {results.chats.map((chat) => (
                <CommandItem
                  key={chat.id}
                  value={`chat ${chat.id}`}
                  onSelect={() => go(detailHref('chat', chat.id))}
                >
                  <MessageSquare /> <span className="truncate">{chat.title}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
          {results && results.tasks.length > 0 && (
            <CommandGroup heading={results.query ? 'Tasks' : 'Recent tasks'}>
              {results.tasks.map((task) => (
                <CommandItem
                  key={task.id}
                  value={`task ${task.id}`}
                  onSelect={() => go(detailHref('task', task.id))}
                >
                  <StatusIcon status={task.status} disabled={task.disabled} />
                  <span className="truncate">{taskTitle(task)}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
        </CommandList>
      </Command>
    </CommandDialog>
  )
}
