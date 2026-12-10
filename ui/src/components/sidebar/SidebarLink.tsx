import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** The bar is easier to see than the background. Both stay the same on hover. */
export const ACTIVE_STYLE =
  'bg-sidebar-accent text-sidebar-accent-foreground shadow-[inset_3px_0_0_var(--highlight)] hover:bg-sidebar-accent dark:hover:bg-sidebar-accent'

interface Props {
  href: string
  active: boolean
  title?: string
  className?: string
  children: ReactNode
}

export function SidebarLink({ href, active, title, className, children }: Props) {
  return (
    <Button
      asChild
      variant="ghost"
      className={cn(
        'hover:bg-sidebar-accent/60 dark:hover:bg-sidebar-accent/60 w-full min-w-0 justify-start gap-3 font-normal',
        active && ACTIVE_STYLE,
        className,
      )}
    >
      <a href={href} title={title} aria-current={active ? 'page' : undefined}>
        {children}
      </a>
    </Button>
  )
}
