import { ChevronRight } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import type { Route, Section } from '@/hooks/useHashRoute'
import { cn } from '@/lib/utils'
import type { RecentItemActions } from './RecentItemMenu'
import { SidebarItem } from './SidebarItem'

export interface RecentItem {
  id: string
  label: string
  icon?: ReactNode
  actions?: RecentItemActions
}

interface Props {
  section: Section
  label: string
  route: Route
  items: RecentItem[] | undefined
  error: string | null
}

export function RecentSection({ section, label, route, items = [], error }: Props) {
  const [open, setOpen] = useState(true)
  const contentId = useId()
  // A run's page and its logs belong to a task, so they keep it selected
  const isOpen =
    route.section === section &&
    (route.view === 'detail' || route.view === 'edit' || route.view === 'run' || route.view === 'logs')
  const selectedId = isOpen ? route.id : null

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
        {label}
        <ChevronRight className={cn('ml-auto', open && 'rotate-90')} />
      </Button>
      <div id={contentId} hidden={!open} className="mt-1">
        {error && (
          <p className="text-destructive px-3.5 py-1 text-xs break-words" role="alert">
            {error}
          </p>
        )}
        {items.length > 0 && (
          <ul className="grid gap-1" aria-label={label}>
            {items.map((item) => (
              <SidebarItem
                key={item.id}
                section={section}
                id={item.id}
                label={item.label}
                selected={item.id === selectedId}
                icon={item.icon}
                actions={item.actions}
              />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
