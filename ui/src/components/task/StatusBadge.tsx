import type { TaskStatus } from '@/api'
import { Badge } from '@/components/ui/badge'
import { STATUS_LABELS } from '@/lib/status'

const STYLES: Record<TaskStatus, string> = {
  scheduled: 'bg-info/15 text-info',
  pending: 'bg-muted text-muted-foreground',
  running: 'bg-warning/15 text-warning',
  success: 'bg-success/15 text-success',
  failed: 'bg-destructive/10 text-destructive',
  cancelling: 'bg-warning/15 text-warning',
  cancelled: 'bg-muted text-muted-foreground',
  interrupted: 'bg-warning/15 text-warning',
}

export function StatusBadge({ status }: { status: TaskStatus }) {
  return <Badge className={STYLES[status]}>{STATUS_LABELS[status]}</Badge>
}
