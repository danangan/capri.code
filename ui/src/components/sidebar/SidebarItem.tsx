import type { HTMLAttributes, ReactNode } from 'react'
import { detailHref, type Section } from '@/hooks/useHashRoute'
import { cn } from '@/lib/utils'
import { RecentItemMenu, type RecentItemActions } from './RecentItemMenu'
import { SidebarLink } from './SidebarLink'

interface Props extends HTMLAttributes<HTMLLIElement> {
  section: Section
  id: string
  label: string
  selected: boolean
  icon?: ReactNode
  actions?: RecentItemActions
}

export function SidebarItem({ section, id, label, selected, icon, actions, className, ...liProps }: Props) {
  return (
    <li className={cn('group relative min-w-0', className)} {...liProps}>
      <SidebarLink
        href={detailHref(section, id)}
        active={selected}
        title={label}
        className={cn(actions && 'pr-10')}
      >
        {icon}
        <span className="truncate">{label}</span>
      </SidebarLink>
      {actions && (
        <div className="absolute top-1/2 right-1.5 -translate-y-1/2">
          <RecentItemMenu label={label} {...actions} />
        </div>
      )}
    </li>
  )
}
