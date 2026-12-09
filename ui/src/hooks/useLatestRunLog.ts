import { useCallback } from 'react'
import { getLatestRunLog } from '@/api'
import { usePolling } from './usePolling'

const POLL_MS = 3000

/** Polls only the run's newest log, which is all the activity shows. The logs tab loads
 * the whole log, and only when the user opens it. `loaded` is false until the first
 * response, so no logs can be told from a pending one.
 * Use the run ID as the component's key, so another run's log isn't kept. */
export function useLatestRunLog(id: string) {
  // Wrapped, so a run without logs isn't the same as one that hasn't answered yet
  const fetcher = useCallback(async () => ({ log: await getLatestRunLog(id) }), [id])
  const { data, error } = usePolling(fetcher, POLL_MS)
  return { log: data?.log ?? null, loaded: data !== null, error }
}
