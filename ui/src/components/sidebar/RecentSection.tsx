import { ChevronRight } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { detailHref, type Route, type Section } from '@/hooks/useHashRoute'
import { cn } from '@/lib/utils'
import { RecentItemMenu, type RecentItemActions } from './RecentItemMenu'
import { SidebarLink } from './SidebarLink'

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
  // The logs page belongs to a task, so it keeps it selected
  const isOpen =
    route.section === section &&
    (route.view === 'detail' || route.view === 'edit' || route.view === 'logs')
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
              <li key={item.id} className="group relative min-w-0">
                <SidebarLink
                  href={detailHref(section, item.id)}
                  active={item.id === selectedId}
                  title={item.label}
                  className={cn(item.actions && 'pr-10')}
                >
                  {item.icon}
                  <span className="truncate">{item.label}</span>
                </SidebarLink>
                {item.actions && (
                  <div className="absolute top-1/2 right-1.5 -translate-y-1/2">
                    <RecentItemMenu label={item.label} {...item.actions} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
