import type { TaskStatus } from '@/api'

export const STATUS_LABELS: Record<TaskStatus, string> = {
  scheduled: 'Scheduled',
  pending: 'Pending',
  running: 'In progress',
  success: 'Success',
  failed: 'Failed',
  cancelling: 'Cancelling',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}
