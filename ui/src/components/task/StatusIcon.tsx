import {
  Ban,
  CircleCheck,
  CircleDashed,
  CircleOff,
  CirclePause,
  CircleX,
  Clock,
  LoaderCircle,
  type LucideIcon,
} from 'lucide-react'
import type { TaskStatus } from '@/api'
import { STATUS_LABELS } from '@/lib/status'
import { cn } from '@/lib/utils'

const SPIN = 'animate-spin motion-reduce:animate-none'

/** Each one has its own shape, so they don't only differ by color. */
const ICONS: Record<TaskStatus, [LucideIcon, string]> = {
  scheduled: [Clock, 'text-info'],
  pending: [CircleDashed, 'text-muted-foreground'],
  running: [LoaderCircle, `text-warning ${SPIN}`],
  success: [CircleCheck, 'text-success'],
  failed: [CircleX, 'text-destructive'],
  cancelling: [LoaderCircle, `text-warning ${SPIN}`],
  cancelled: [Ban, 'text-muted-foreground'],
  interrupted: [CirclePause, 'text-warning'],
}

export function StatusIcon({ status, disabled = false }: { status: TaskStatus; disabled?: boolean }) {
  const [Icon, style] = disabled ? ([CircleOff, 'text-muted-foreground'] as const) : ICONS[status]
  const label = disabled ? 'Disabled' : STATUS_LABELS[status]
  return (
    <span role="img" aria-label={label} title={label}>
      <Icon className={cn('size-4', style)} aria-hidden />
    </span>
  )
}
