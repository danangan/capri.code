import type { Task } from '@/api'

export const DELETE_CHAT_TITLE = 'Delete this chat?'
export const DELETE_CHAT_DESCRIPTION =
  "This can't be undone. A reply in progress stops, and the chat's sandbox VM and files are deleted. Any branch or pull request it created will stay as is."

export const DELETE_TASK_TITLE = 'Delete this task?'
export const DELETE_TASK_DESCRIPTION =
  "This can't be undone. It also deletes the task's schedule, runs and logs. Any branch or pull request it created stays on GitHub."

export function taskDeleteDisabledReason(task: Task): string | undefined {
  return task.status === 'running' || task.status === 'cancelling' || task.status === 'interrupted'
    ? "A running task can't be deleted"
    : undefined
}
