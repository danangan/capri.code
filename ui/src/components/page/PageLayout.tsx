import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface Props {
  /** Without a title or actions, the page has no header. */
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  /** Stays below the content, which scrolls. */
  footer?: ReactNode
  /** On the right, or below everything else in a narrow window. */
  panel?: ReactNode
  children: ReactNode
}

export function PageLayout({ title, subtitle, actions, footer, panel, children }: Props) {
  return (
    <div className="flex h-full flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
      <section
        className={cn(
          'flex min-h-0 min-w-0 flex-1 flex-col',
          // In a narrow window, the panel comes right after this, and they scroll together
          panel && 'flex-none lg:flex-1',
        )}
      >
        {(title || actions) && (
          <header className="flex min-h-16 shrink-0 flex-wrap items-center gap-3 border-b px-5 py-2.5">
            <div className="min-w-0">
              {title && <h1 className="flex items-center gap-3 text-base font-medium">{title}</h1>}
              {subtitle && <p className="text-muted-foreground text-xs break-words">{subtitle}</p>}
            </div>
            {actions && <div className="ml-auto flex max-w-full shrink-0 gap-2">{actions}</div>}
          </header>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-6">
          <div className="mx-auto flex min-h-full max-w-3xl flex-col gap-6">{children}</div>
        </div>
        {footer && (
          <div className="shrink-0 px-5 pb-4">
            <div className="mx-auto max-w-3xl">{footer}</div>
          </div>
        )}
      </section>
      {panel}
    </div>
  )
}
