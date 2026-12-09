import {
  Check,
  ChevronRight,
  Clock3,
  FileDiff,
  GitBranch,
  GitPullRequest,
  History,
  LayoutGrid,
  MessageSquare,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react'
import { LogoMark } from '@/components/app/Logo'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

const TASKS = [
  { name: 'Fix the double-charge bug', active: true },
  { name: 'Review the new auth flow', active: false },
  { name: 'Weekly dependency audit', active: false },
]

const LOG = [
  { time: '10:42:01', text: 'Read 3 files, searched the checkout flow', done: true },
  { time: '10:42:18', text: 'Reproduced the double submit against a test charge', done: true },
  { time: '10:43:06', text: 'Editing createCharge() and the pay button', done: true },
  { time: '10:44:31', text: 'Running the payments test suite', done: true },
  { time: '10:45:02', text: 'Pushing agent/fix-double-charge', done: false },
]

export function AppPreview({ className }: { className?: string }) {
  return (
    <div className={cn('relative min-w-0', className)} aria-hidden="true">
      <div className="bg-primary/20 absolute -inset-6 -z-10 rounded-[2rem] blur-3xl" />
      <div className="app-shadow bg-card w-full overflow-hidden rounded-2xl">
        {/* Window chrome */}
        <div className="border-border/70 flex h-10 items-center gap-2 border-b px-3.5">
          <span className="size-2.5 rounded-full bg-[#ff5f57]" />
          <span className="size-2.5 rounded-full bg-[#febc2e]" />
          <span className="size-2.5 rounded-full bg-[#28c840]" />
          <span className="text-muted-foreground mx-auto font-mono text-[11px]">capri</span>
          <Badge variant="outline" className="font-mono text-[10px]">
            Local
          </Badge>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-[170px_minmax(0,1fr)]">
          {/* Sidebar */}
          <aside className="border-border/70 bg-sidebar/80 hidden border-r p-3 sm:block">
            <div className="mb-4 flex items-center gap-2 px-1.5">
              <LogoMark className="size-5" />
              <span className="text-muted-foreground font-mono text-[10px] tracking-wider">
                WORKSPACE
              </span>
            </div>
            <div className="grid gap-0.5 text-[11px]">
              <SidebarItem icon={Sparkles} label="New task" active />
              <SidebarItem icon={MessageSquare} label="Chats" />
              <SidebarItem icon={History} label="History" />
              <SidebarItem icon={LayoutGrid} label="Skills" />
            </div>
            <p className="text-muted-foreground mt-5 mb-2 px-1.5 font-mono text-[9px] tracking-widest">
              RECENT
            </p>
            <div className="grid gap-0.5">
              {TASKS.map((task) => (
                <div
                  key={task.name}
                  className={cn(
                    'truncate rounded-md px-1.5 py-1.5 text-[11px]',
                    task.active
                      ? 'bg-sidebar-accent text-sidebar-accent-foreground'
                      : 'text-muted-foreground',
                  )}
                >
                  {task.name}
                </div>
              ))}
            </div>
          </aside>

          {/* Task detail */}
          <div className="min-w-0 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary" className="gap-1 font-mono text-[10px]">
                <GitBranch className="size-3" />
                acme/storefront
              </Badge>
              <Badge className="gap-1 text-[10px]">
                <span className="bg-primary-foreground animate-pulse-dot size-1.5 rounded-full" />
                Running
              </Badge>
              <span className="text-muted-foreground ml-auto flex items-center gap-1 text-[10px]">
                <Clock3 className="size-3" />
                8m 12s
              </span>
            </div>

            <h3 className="mt-3 font-mono text-[15px] leading-snug font-semibold">
              Fix the double-charge bug in checkout
            </h3>
            <p className="text-muted-foreground mt-1 text-[11px]">
              Customers are charged twice when they double-click Pay. Find the cause and fix it.
            </p>

            <div className="bg-muted mt-3 h-1 overflow-hidden rounded-full">
              <div className="bg-primary h-full w-[82%] rounded-full" />
            </div>

            <div className="mt-4 grid gap-2">
              {LOG.map((line) => (
                <div key={line.time} className="flex items-start gap-2">
                  <span
                    className={cn(
                      'mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full',
                      line.done ? 'bg-success/15 text-success' : 'bg-primary/15 text-primary',
                    )}
                  >
                    {line.done ? <Check className="size-2.5" /> : <Terminal className="size-2.5" />}
                  </span>
                  <p className="min-w-0 text-[11px] leading-4 break-words">
                    <span className="text-muted-foreground mr-2 font-mono text-[9px]">
                      {line.time}
                    </span>
                    {line.text}
                  </p>
                </div>
              ))}
            </div>

            <div className="border-border/70 mt-4 grid gap-2 rounded-xl border bg-background/40 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="flex size-6 items-center justify-center rounded-lg bg-[#2ea043]/15 text-[#3fb950]">
                  <GitPullRequest className="size-3.5" />
                </span>
                <span className="text-[11px] font-medium">Draft pull request ready</span>
                <Badge variant="outline" className="ml-auto font-mono text-[9px]">
                  #128
                </Badge>
              </div>
              <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[9px]">
                <span className="flex items-center gap-1">
                  <FileDiff className="size-3" />
                  +38 −9
                </span>
                <span className="text-success flex items-center gap-1">
                  <Check className="size-3" />
                  12 tests passed
                </span>
                <span className="flex items-center gap-1">
                  <ShieldCheck className="size-3" />
                  Guardrails on
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Floating receipt */}
      <div className="border-border/80 bg-card/95 app-shadow absolute -right-5 -bottom-7 hidden w-44 rounded-xl border p-3 backdrop-blur sm:block">
        <div className="flex items-center gap-2">
          <span className="bg-success/15 text-success flex size-6 items-center justify-center rounded-full">
            <Check className="size-3.5" />
          </span>
          <div>
            <p className="text-[10px] font-medium">Tests passed</p>
            <p className="text-muted-foreground font-mono text-[9px]">pytest · 12 passed</p>
          </div>
        </div>
      </div>

      {/* Floating credential card */}
      <div className="border-border/80 bg-card/95 app-shadow absolute -top-6 -left-6 hidden items-center gap-2 rounded-xl border px-3 py-2.5 backdrop-blur lg:flex">
        <ShieldCheck className="text-sandbox size-4" />
        <div>
          <p className="text-[10px] font-medium">Credentials encrypted</p>
          <p className="text-muted-foreground font-mono text-[9px]">stored on this machine</p>
        </div>
        <ChevronRight className="text-muted-foreground size-3" />
      </div>
    </div>
  )
}

function SidebarItem({
  icon: Icon,
  label,
  active = false,
}: {
  icon: typeof Sparkles
  label: string
  active?: boolean
}) {
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-md px-1.5 py-1.5',
        active ? 'bg-primary/10 text-foreground' : 'text-muted-foreground',
      )}
    >
      <Icon className={cn('size-3.5', active && 'text-primary')} />
      {label}
    </div>
  )
}
