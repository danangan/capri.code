import { Pin } from 'lucide-react'
import { useId, useState } from 'react'
import { StatusIcon } from '@/components/task/StatusIcon'
import { Button } from '@/components/ui/button'
import type { Route } from '@/hooks/useHashRoute'
import type { PinnedItem } from './pinned'
import type { RecentItemActions } from './RecentItemMenu'
import { SidebarItem } from './SidebarItem'

interface Props {
  route: Route
  items: (PinnedItem & { actions: RecentItemActions })[]
  error: string | null
}

export function PinnedSection({ route, items, error }: Props) {
  const [open, setOpen] = useState(true)
  const contentId = useId()
  if (items.length === 0 && !error) return null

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
      </Button>
      <div id={contentId} hidden={!open} className="mt-1">
        {error && (
          <p className="text-destructive px-3.5 py-1 text-xs break-words" role="alert">
            {error}
          </p>
        )}
        {items.length > 0 && (
          <ul className="grid gap-1" aria-label="Pinned items">
            {items.map((item) => {
              const selected =
                route.section === item.section &&
                (route.view === 'detail' || route.view === 'edit' || route.view === 'logs') &&
                route.id === item.id
              return (
                <SidebarItem
                  key={`${item.section}-${item.id}`}
                  section={item.section}
                  id={item.id}
                  label={item.label}
                  selected={selected}
                  icon={item.status ? <StatusIcon status={item.status} /> : undefined}
                  actions={item.actions}
                />
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}
