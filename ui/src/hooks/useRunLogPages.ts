import { useCallback, useEffect, useState } from 'react'
import { getRunLogs, isUnfinished } from '@/api'
import { usePolling } from './usePolling'

const PAGE_SIZE = 10
const POLL_MS = 3000

/** Pages through a run's logs, 10 at a time, oldest first unless `order` is desc. Pages
 * start from 0. A run that has ended isn't polled, since its logs can't grow. Use the
 * order and search as the component's key, so changing them starts again from the first page. */
export function useRunLogPages(id: string, order: 'asc' | 'desc', search = '') {
  const [page, setPage] = useState(0)
  const fetcher = useCallback(
    async () => ({ page, ...(await getRunLogs(id, PAGE_SIZE, page * PAGE_SIZE, order, search)) }),
    [id, order, page, search],
  )
  // Until a response says the run ended
  const [polling, setPolling] = useState(true)
  const { data, error, refresh } = usePolling(fetcher, polling ? POLL_MS : null)

  useEffect(() => {
    refresh()
  }, [page, refresh])

  useEffect(() => {
    if (data && !isUnfinished(data.run.status)) setPolling(false)
  }, [data])

  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE))
  // Otherwise, the new page is still loading
  const loaded = data?.page === page
  // The last items were deleted
  const lastPage = pages - 1
  useEffect(() => {
    if (loaded && page > lastPage) setPage(lastPage)
  }, [loaded, page, lastPage])

  return {
    logs: loaded ? data.items : null,
    /** The run the logs belong to, from any page's response. */
    run: data?.run ?? null,
    total: data?.total ?? 0,
    error,
    page,
    pages,
    setPage,
  }
}
