import { PanelLeftClose } from 'lucide-react'
import { Logo } from '@/components/app/Logo'
import { Button } from '@/components/ui/button'
import { MenuDrawer } from './MenuDrawer'
import { SidebarContent, type SidebarProps } from './SidebarContent'
import { DEFAULT_WIDTH } from './useSidebarLayout'

interface Props extends SidebarProps {
  hidden: boolean
  onResize: (width: number) => void
  onHide: () => void
}

export function Sidebar({ hidden, onResize, onHide, ...props }: Props) {
  function startResize(e: React.PointerEvent<HTMLDivElement>) {
    e.preventDefault()
    const handle = e.currentTarget
    handle.setPointerCapture(e.pointerId)
    // The sidebar starts at the window's left edge, so the pointer's x is its width
    const move = (event: PointerEvent) => onResize(event.clientX)
    const stop = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', stop)
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', stop)
  }

  return (
    <>
      <MenuDrawer {...props} />
      <div
        className={
          hidden ? 'hidden' : 'text-sidebar-foreground relative hidden min-h-0 flex-col md:flex'
        }
      >
        <div className="flex items-center justify-between py-4 pr-3 pl-5">
          <Logo />
          <Button
            variant="ghost"
            size="icon-sm"
            className="text-muted-foreground hover:bg-sidebar-accent dark:hover:bg-sidebar-accent"
            aria-label="Hide sidebar"
            title="Hide sidebar (⌘B)"
            onClick={onHide}
          >
            <PanelLeftClose />
          </Button>
        </div>
        <div className="min-h-0 flex-1">
          <SidebarContent {...props} />
        </div>
        {/* Drag to resize, double-click for the default width */}
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          title="Drag to resize, double-click to reset"
          className="hover:bg-highlight/40 absolute inset-y-0 -right-1 w-2 cursor-col-resize transition-colors"
          onPointerDown={startResize}
          onDoubleClick={() => onResize(DEFAULT_WIDTH)}
        />
      </div>
    </>
  )
}
