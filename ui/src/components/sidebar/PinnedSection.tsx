import { ChevronRight, MessageSquare, Pin } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { StatusIcon } from '@/components/task/StatusIcon'
import { Button } from '@/components/ui/button'
import type { Route } from '@/hooks/useHashRoute'
import { reorderPinnedItems } from '@/api'
import { cn } from '@/lib/utils'
import type { PinnedItem } from './pinned'
import type { RecentItemActions } from './RecentItemMenu'
import { SidebarItem } from './SidebarItem'
import { useSectionOpen } from './useSectionOpen'

type Item = PinnedItem & { actions: RecentItemActions }

interface Props {
  route: Route
  items: Item[]
  error: string | null
  onReordered: () => void
}

export function PinnedSection({ route, items, error, onReordered }: Props) {
  const [open, setOpen] = useSectionOpen('pinned')
  const [local, setLocal] = useState(items)
  const [dragging, setDragging] = useState<string | null>(null)
  const dragId = useRef<string | null>(null)
  const localRef = useRef(items)
  const suppressClick = useRef(false)
  const contentId = useId()

  useEffect(() => {
    // The sidebar refreshes every few seconds, which would undo a drag in progress
    if (dragId.current) return
    setLocal(items)
    localRef.current = items
  }, [items])

  if (local.length === 0 && !error) return null

  const keyOf = (item: Item) => `${item.section}-${item.id}`

  function onDragStart(e: React.DragEvent, id: string) {
    // WebKit, as in the app's window, may not start a drag without data
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', id)
    dragId.current = id
    setDragging(id)
    suppressClick.current = true
  }

  function onDragOver(e: React.DragEvent, overId: string) {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    const from = dragId.current
    if (!from || from === overId) return
    setLocal((prev) => {
      const fromIndex = prev.findIndex((it) => keyOf(it) === from)
      const toIndex = prev.findIndex((it) => keyOf(it) === overId)
      if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return prev
      const next = [...prev]
      const [moved] = next.splice(fromIndex, 1)
      next.splice(toIndex, 0, moved)
      localRef.current = next
      return next
    })
  }

  async function onDrop(e: React.DragEvent) {
    e.preventDefault()
    const from = dragId.current
    dragId.current = null
    setDragging(null)
    // keep suppressClick true briefly so the link click from drop doesn't navigate
    window.setTimeout(() => {
      suppressClick.current = false
    }, 0)
    if (!from) return
    const next = localRef.current
    // Only persist if order changed relative to props.
    const nextKeys = next.map(keyOf)
    const prevKeys = items.map(keyOf)
    if (nextKeys.join('|') === prevKeys.join('|')) return
    try {
      await reorderPinnedItems(next.map((it) => ({ kind: it.section, id: it.id })))
      onReordered()
    } catch {
      // revert on failure
      setLocal(items)
      localRef.current = items
    }
  }

  function onDragEnd() {
    if (dragId.current) {
      // cancelled drag (no drop)
      dragId.current = null
      setLocal(items)
      localRef.current = items
    }
    setDragging(null)
    window.setTimeout(() => {
      suppressClick.current = false
    }, 0)
  }

  /** Moves an item one place, as dragging would, from its menu or with ⌥↑ and ⌥↓. */
  async function move(key: string, by: -1 | 1) {
    const prev = localRef.current
    const from = prev.findIndex((it) => keyOf(it) === key)
    const to = from + by
    if (from < 0 || to < 0 || to >= prev.length) return
    const next = [...prev]
    const [moved] = next.splice(from, 1)
    next.splice(to, 0, moved)
    setLocal(next)
    localRef.current = next
    // Keep the keyboard on the item that moved
    requestAnimationFrame(() =>
      document.querySelector<HTMLElement>(`[data-testid="pinned-${key}"] a`)?.focus(),
    )
    try {
      await reorderPinnedItems(next.map((it) => ({ kind: it.section, id: it.id })))
      onReordered()
    } catch {
      setLocal(items)
      localRef.current = items
    }
  }

  function onClickCapture(e: React.MouseEvent) {
    if (suppressClick.current) {
      e.preventDefault()
      e.stopPropagation()
    }
  }

  return (
    <section>
      <Button
        variant="ghost"
        size="sm"
        className="text-muted-foreground w-full justify-start px-3.5 font-normal hover:bg-transparent aria-expanded:bg-transparent aria-expanded:text-muted-foreground dark:hover:bg-transparent"
        aria-expanded={open}
        aria-controls={contentId}
        onClick={() => setOpen(!open)}
      >
        <Pin /> Pinned items
        <ChevronRight className={cn('ml-auto', open && 'rotate-90')} />
      </Button>
      <div id={contentId} hidden={!open} className="mt-1">
        {error && (
          <p className="text-destructive px-3.5 py-1 text-xs break-words" role="alert">
            {error}
          </p>
        )}
        {local.length > 0 && (
          // A long list scrolls rather than pushing the recent lists out of sight
          <ul className="grid max-h-80 gap-1 overflow-y-auto" aria-label="Pinned items">
            {local.map((item, index) => {
              const key = keyOf(item)
              const selected =
                route.section === item.section &&
                (route.view === 'detail' ||
                  route.view === 'edit' ||
                  route.view === 'run' ||
                  route.view === 'logs') &&
                route.id === item.id
              return (
                <SidebarItem
                  key={key}
                  section={item.section}
                  id={item.id}
                  label={item.label}
                  selected={selected}
                  icon={
                    item.status ? (
                      <StatusIcon status={item.status} disabled={item.disabled} />
                    ) : (
                      <MessageSquare className="text-muted-foreground" />
                    )
                  }
                  actions={{
                    ...item.actions,
                    onMoveUp: index > 0 ? () => void move(key, -1) : undefined,
                    onMoveDown: index < local.length - 1 ? () => void move(key, 1) : undefined,
                  }}
                  aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
                  onKeyDown={(e) => {
                    if (!e.altKey || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return
                    e.preventDefault()
                    void move(key, e.key === 'ArrowUp' ? -1 : 1)
                  }}
                  draggable
                  onDragStart={(e) => onDragStart(e, key)}
                  onDragOver={(e) => onDragOver(e, key)}
                  onDrop={onDrop}
                  onDragEnd={onDragEnd}
                  onClickCapture={onClickCapture}
                  className={dragging === key ? 'opacity-50' : undefined}
                  data-testid={`pinned-${key}`}
                />
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}
