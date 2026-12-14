import { request } from './client'
import { type Filters, type Page, bulkDelete, pageQuery } from './shared'

/** An interrupted run continues when the worker starts again. */
export type RunStatus = 'running' | 'success' | 'failed' | 'cancelling' | 'cancelled' | 'interrupted'

/** The latest run's status, unless the task is waiting for a run or was cancelled
 * before its first one. */
export type TaskStatus = RunStatus | 'scheduled' | 'pending'

export interface Task {
  id: string
  title: string | null
  instruction: string
  /** null for the default, which is to open a pull request. */
  system_prompt: string | null
  repo: string | null
  repos: string[]
  model: string | null
  timeout_minutes: number
  status: TaskStatus
  /** Cron, or null for a one-time task. */
  schedule: string | null
  timezone: string | null
  /** null for a one-time or disabled task. */
  next_run_at: string | null
  /** Only a scheduled task can be. Its runs don't start. */
  disabled: boolean
  pinned: boolean
  pinned_at: string | null
  created_at: string
  updated_at: string
  /** Of all its runs */
  input_tokens: number
  output_tokens: number
  /** When its latest run started. Only in lists. */
  last_run_at?: string | null
}

export interface Run {
  id: string
  /** The model this run used, or null for a run saved before models were recorded. */
  model: string | null
  status: RunStatus
  result: string | null
  /** The pull request the agent reported, if any. */
  pr_url: string | null
  /** Generic labelled outcomes the agent reported. */
  results: { title: string; value: string }[]
  started_at: string
  finished_at: string | null
  input_tokens: number
  output_tokens: number
  /** The conversation's size at the last model call, 0 if the LLM provider didn't report it */
  context_tokens: number
  /** The run's model's */
  context_window: number
}

/** A run on its own page, with the task it belongs to, which the run's id alone
 * doesn't say. */
export interface RunDetail extends Run {
  task: { id: string; title: string | null; instruction: string }
}

export interface TaskRequest {
  title?: string
  instruction: string
  /** Replaces the default. The repo is only optional with one. */
  system_prompt?: string
  repo?: string
  repos?: string[]
  /** One the LLM provider lists. The API has no default. */
  model: string
  /** 1 to 720, 15 by default */
  timeout_minutes?: number
  schedule?: string
  timezone?: string
  /** Omit to keep it as it is: enabled for a new task. */
  disabled?: boolean
}

export interface RunLog {
  seq: number
  type: 'system' | 'human' | 'ai' | 'tool' | 'summary' | 'error' | 'cancelled' | 'interrupted'
  content: string
  created_at: string
  // Only for 'ai'
  reasoning?: string
  // args is text if it couldn't be parsed
  tool_calls?: { id?: string | null; name: string | null; args: Record<string, unknown> | string | null; error?: string | null }[]
  /** Only for 'tool': the call this result answers. */
  tool_call_id?: string | null
  input_tokens?: number
  output_tokens?: number
  // Only for 'tool'
  name?: string | null
  failed?: boolean
}

export const createTask = (task: TaskRequest) =>
  request<{ id: string }>('/tasks', { method: 'POST', body: JSON.stringify(task) })

/** Filters: search, status and scheduled. */
export const listTasks = (limit: number, offset: number, filters: Filters = {}) =>
  request<Page<Task>>(`/tasks?${pageQuery(limit, offset, filters)}`)

export const getTask = (id: string) => request<Task>(`/tasks/${encodeURIComponent(id)}`)

export interface TaskTokens {
  input_tokens: number
  output_tokens: number
}

/** Summed tokens of all runs, computed lazily and cached server-side. */
export const getTaskTokens = (id: string) =>
  request<TaskTokens>(`/tasks/${encodeURIComponent(id)}/tokens`)

export const pinTask = (id: string) =>
  request<Task>(`/tasks/${encodeURIComponent(id)}/pin`, { method: 'POST' })

export const unpinTask = (id: string) =>
  request<Task>(`/tasks/${encodeURIComponent(id)}/unpin`, { method: 'POST' })

/** Replaces the task's fields. Takes effect from its next run. */
export const updateTask = (id: string, task: TaskRequest) =>
  request<Task>(`/tasks/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(task) })

export const listRuns = (
  taskId: string,
  limit: number,
  offset: number,
  filters: { status?: string; order?: 'asc' | 'desc' } = {},
) => {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if (filters.status) params.set('status', filters.status)
  if (filters.order) params.set('order', filters.order)
  return request<Page<Run>>(`/tasks/${encodeURIComponent(taskId)}/runs?${params}`)
}

/** A run, with the task it belongs to. */
export const getRun = (id: string) => request<RunDetail>(`/runs/${encodeURIComponent(id)}`)

/** A page of the run's logs, oldest first unless `order` is desc. */
export interface RunLogsPage extends Page<RunLog> {
  /** The run the logs belong to, so the page can show its details. */
  run: Run
}

/** A page of the run's logs, oldest first unless `order` is desc. */
export const getRunLogs = (
  id: string,
  limit: number,
  offset: number,
  order: 'asc' | 'desc' = 'asc',
  search = '',
) => {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
    order,
  })
  if (search) params.set('search', search)
  return request<RunLogsPage>(`/runs/${encodeURIComponent(id)}/logs?${params}`)
}

/** The newest log, or null if the run has none yet. The activity polls this one instead
 * of the whole log. */
export const getLatestRunLog = (id: string) =>
  request<RunLog | null>(`/runs/${encodeURIComponent(id)}/logs/latest`)

export const retryTask = (id: string) =>
  request<void>(`/tasks/${encodeURIComponent(id)}/retry`, { method: 'POST' })

export const cancelTask = (id: string) =>
  request<void>(`/tasks/${encodeURIComponent(id)}/cancel`, { method: 'POST' })

/** Stops a scheduled task's later runs. A run in progress continues. */
export const disableTask = (id: string) =>
  request<void>(`/tasks/${encodeURIComponent(id)}/disable`, { method: 'POST' })

/** Its next run is the next scheduled time from now. */
export const enableTask = (id: string) =>
  request<void>(`/tasks/${encodeURIComponent(id)}/enable`, { method: 'POST' })

export const deleteTask = (id: string) =>
  request<void>(`/tasks/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const deleteTasks = (ids: string[]) => bulkDelete('/tasks', ids)
