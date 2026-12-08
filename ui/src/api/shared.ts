import { request } from './client'
import { type TaskStatus } from './tasks'
import { type ReplyStatus } from './chats'

export interface Page<T> {
  items: T[]
  total: number
}

/** Query parameters. Empty ones are left out. */
export type Filters = Record<string, string>

export interface BulkDeleteResult {
  /** The ones that are running. */
  kept: string[]
}

export function pageQuery(limit: number, offset: number, filters: Filters) {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  for (const [name, value] of Object.entries(filters)) {
    if (value) query.set(name, value)
  }
  return query
}

/** The most IDs the API accepts at once, and the largest page it returns. */
export const MAX_BATCH = 100

/** For up to MAX_BATCH IDs. */
export const bulkDelete = (path: string, ids: string[]) =>
  request<BulkDeleteResult>(`${path}/bulk-delete`, {
    method: 'POST',
    body: JSON.stringify({ ids }),
  })

/** Gets the IDs from every page. */
export async function listAllIds(
  fetchPage: (limit: number, offset: number) => Promise<Page<{ id: string }>>,
): Promise<string[]> {
  const ids = new Set<string>()
  let total = 0
  let offset = 0
  do {
    const page = await fetchPage(MAX_BATCH, offset)
    page.items.forEach((item) => ids.add(item.id))
    total = page.total
    offset += MAX_BATCH
  } while (offset < total)
  return [...ids]
}

export const isActive = (status: TaskStatus | ReplyStatus) =>
  status === 'pending' || status === 'running' || status === 'cancelling'

/** Also an interrupted run, which continues when the worker starts again. */
export const isUnfinished = (status: TaskStatus) => isActive(status) || status === 'interrupted'
