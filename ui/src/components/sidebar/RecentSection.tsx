import { ChevronRight, type LucideIcon } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { historyHref, type Route, type Section } from '@/hooks/useHashRoute'
import { cn } from '@/lib/utils'
import type { RecentItemActions } from './RecentItemMenu'
import { SidebarItem } from './SidebarItem'
import { SidebarLink } from './SidebarLink'
import { useSectionOpen } from './useSectionOpen'

export interface RecentItem {
  id: string
  label: string
  icon?: ReactNode
  actions?: RecentItemActions
}

interface Props {
  section: Section
  label: string
  /** Of the link to the whole history, which is always listed. */
  allLabel: string
  AllIcon: LucideIcon
  route: Route
  items: RecentItem[] | undefined
  error: string | null
}

export function RecentSection({ section, label, allLabel, AllIcon, route, items = [], error }: Props) {
  const [open, setOpen] = useSectionOpen(section)
  const contentId = useId()
  // A run's page and its logs belong to a task, so they keep it selected
  const isOpen =
    route.section === section &&
    (route.view === 'detail' || route.view === 'edit' || route.view === 'run' || route.view === 'logs')
  const selectedId = isOpen ? route.id : null
  const historyOpen = route.section === section && route.view === 'history'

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
        <SidebarLink
          href={historyHref(section)}
          active={historyOpen}
          className="text-muted-foreground mt-1"
        >
          <AllIcon /> {allLabel}
        </SidebarLink>
      </div>
    </section>
  )
}
