import {
  Box,
  CircleStop,
  Clock,
  Ellipsis,
  FolderGit2,
  GitPullRequest,
  ListChecks,
  ListPlus,
  MessagesSquare,
  Pencil,
  Settings,
  Sparkles,
  SquarePen,
  type LucideIcon,
} from 'lucide-react'
import type { TaskStatus } from '@/api'
import { LogoMark } from '@/components/app/Logo'
import { ACTIVE_STYLE } from '@/components/sidebar/SidebarLink'
import { StatusBadge } from '@/components/task/StatusBadge'
import { StatusIcon } from '@/components/task/StatusIcon'
import { cn } from '@/lib/utils'

const NAV: [LucideIcon, string][] = [
  [SquarePen, 'New chat'],
  [ListPlus, 'New task'],
  [MessagesSquare, 'Chats'],
  [ListChecks, 'Tasks'],
  [Settings, 'Settings'],
]
const CHATS = ['Why is checkout slow?', 'Explain the auth middleware']
const TASKS: [string, TaskStatus][] = [
  ['Fix the double-charge bug', 'running'],
  ['Weekly dependency audit', 'scheduled'],
  ['Review the new auth flow', 'success'],
]
const DETAILS: [LucideIcon, string, string][] = [
  [FolderGit2, 'Repository', 'acme/storefront'],
  [Sparkles, 'Model', 'qwen3-coder'],
  [Clock, 'Timeout', '15 minutes'],
]

/** The task page as the app shows it, with a run in progress. */
export function AppPreview({ className }: { className?: string }) {
  return (
    <div className={cn('relative min-w-0', className)} aria-hidden="true">
      <div className="bg-primary/20 absolute -inset-6 -z-10 rounded-[2rem] blur-3xl" />
      <div className="app-shadow bg-sidebar w-full overflow-hidden rounded-2xl">
        {/* Window chrome */}
        <div className="flex h-9 items-center gap-2 px-3.5">
          <span className="size-2.5 rounded-full bg-[#ff5f57]" />
          <span className="size-2.5 rounded-full bg-[#febc2e]" />
          <span className="size-2.5 rounded-full bg-[#28c840]" />
          <span className="text-muted-foreground mx-auto pr-12 font-mono text-[11px]">capri</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-[168px_minmax(0,1fr)]">
          <Sidebar />
          <TaskPage />
        </div>
      </div>

      {/* What the run does, beyond what this screen shows */}
      <FloatingCard
        className="-top-6 -left-6 hidden lg:flex"
        icon={<Box className="text-sandbox size-4" />}
        title="Its own sandbox VM"
        detail="only this task's folder"
      />
      <FloatingCard
        className="-right-5 -bottom-7 hidden sm:flex"
        icon={<GitPullRequest className="text-success size-4" />}
        title="Opened pull request #128"
        detail="capri/fix-double-charge"
      />
    </div>
  )
}

function Sidebar() {
  return (
    <aside className="text-sidebar-foreground hidden px-2 pb-3 sm:block">
      <div className="mb-3 flex items-center gap-2 px-2">
        <LogoMark className="size-5" />
        <span className="font-heading text-[12px] font-bold">
          capri<span className="text-brand">_</span>
        </span>
      </div>
      <div className="grid gap-0.5 text-[11px]">
        {NAV.map(([Icon, label]) => (
          <div key={label} className="flex items-center gap-2 rounded-md px-2 py-1.5">
            <Icon className="size-3.5" />
            {label}
          </div>
        ))}
      </div>
      <Section label="Recent chats">
        {CHATS.map((chat) => (
          <div key={chat} className="truncate rounded-md px-2 py-1.5">
            {chat}
          </div>
        ))}
      </Section>
      <Section label="Recent tasks">
        {TASKS.map(([task, status], i) => (
          <div
            key={task}
            className={cn(
              'flex items-center gap-2 rounded-md px-2 py-1.5 [&_svg]:size-3.5',
              i === 0 && ACTIVE_STYLE,
            )}
          >
            <StatusIcon status={status} />
            <span className="truncate">{task}</span>
          </div>
        ))}
      </Section>
    </aside>
  )
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <p className="text-muted-foreground mt-4 mb-1 px-2 text-[10px]">{label}</p>
      <div className="grid gap-0.5 text-[11px]">{children}</div>
    </>
  )
}

function TaskPage() {
  return (
    <div className="bg-background m-1.5 min-w-0 rounded-xl p-4 sm:ml-0">
      <h3 className="font-heading truncate text-[14px] leading-snug font-semibold">
        Fix the double-charge bug
      </h3>
      <div className="mt-1 flex items-center gap-2">
        <span className="[&>*]:h-4 [&>*]:px-1.5 [&>*]:text-[9px]">
          <StatusBadge status="running" />
        </span>
        <span className="text-muted-foreground truncate text-[10px]">One-time</span>
        <div className="ml-auto flex shrink-0 items-center gap-1">
          <FakeButton icon={CircleStop} label="Cancel" />
          <FakeButton icon={Pencil} label="Edit" />
          <Ellipsis className="text-muted-foreground mx-1 size-3.5" />
        </div>
      </div>

      <p className="text-muted-foreground mt-3 font-mono text-[9px] tracking-wider">INSTRUCTION</p>
      <p className="border-border mt-1 border-l-2 pl-2.5 text-[11px] leading-relaxed">
        Customers are charged twice when they double-click Pay. Find the cause, fix it and add a
        test.
      </p>

      <div className="border-border mt-3 grid grid-cols-3 gap-2 border-b pb-3">
        {DETAILS.map(([Icon, label, value]) => (
          <div key={label} className="flex min-w-0 gap-1.5">
            <Icon className="text-muted-foreground mt-0.5 size-3 shrink-0" />
            <div className="min-w-0">
              <p className="text-muted-foreground text-[9px]">{label}</p>
              <p className="truncate text-[11px]">{value}</p>
            </div>
          </div>
        ))}
      </div>

      <p className="font-heading mt-3 text-[12px] font-semibold">
        Runs <span className="text-muted-foreground font-normal">1</span>
      </p>
      <div className="border-border mt-2 rounded-lg border">
        <div className="flex items-center gap-2 px-3 py-2">
          <span className="[&>*]:h-4 [&>*]:px-1.5 [&>*]:text-[9px]">
            <StatusBadge status="running" />
          </span>
          <span className="text-[10px]">Started 8m ago</span>
          <span className="text-muted-foreground ml-auto font-mono text-[9px]">
            Running · a3f9c1e2
          </span>
        </div>
        <div className="border-border border-t px-3 py-2.5">
          <div className="bg-muted inline-flex rounded-md p-0.5 text-[10px]">
            <span className="bg-background rounded px-2 py-0.5 font-medium">Activity</span>
            <span className="text-muted-foreground px-2 py-0.5">Logs</span>
          </div>
          <div className="bg-muted mt-2 rounded-lg p-3">
            <p className="text-[11px] font-medium">Using run_command</p>
            <p className="text-muted-foreground mt-0.5 text-[10px]">
              Running for 8m 12s · Last update 3s ago
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}

function FakeButton({ icon: Icon, label }: { icon: LucideIcon; label: string }) {
  return (
    <span className="border-border bg-secondary flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-medium">
      <Icon className="size-3" />
      {label}
    </span>
  )
}

function FloatingCard({
  className,
  icon,
  title,
  detail,
}: {
  className: string
  icon: React.ReactNode
  title: string
  detail: string
}) {
  return (
    <div
      className={cn(
        'border-border/80 bg-card/95 app-shadow absolute items-center gap-2 rounded-xl border px-3 py-2.5 backdrop-blur',
        className,
      )}
    >
      {icon}
      <div>
        <p className="text-[10px] font-medium">{title}</p>
        <p className="text-muted-foreground font-mono text-[9px]">{detail}</p>
      </div>
    </div>
  )
}
