import { useCallback, useEffect, useRef, useState } from 'react'
import { getUsage, type Usage, type UsageDays, USAGE_DAYS } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { LoadingDots } from '@/components/common/LoadingDots'
import { SegmentedControl } from '@/components/common/SegmentedControl'
import { PageLayout } from '@/components/page/PageLayout'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { errorMessage } from '@/lib/errors'
import { formatTokens } from '@/lib/tokens'
import { cn } from '@/lib/utils'
import { UsageChart } from './UsageChart'

/** A run or a reply changes it, so it doesn't need to be faster. */
const POLL_MS = 30_000

/** A response, and the range it was for. */
interface Fetched {
  days: UsageDays
  usage: Usage
}

/**
 * Keeps the last response while the next one loads, and remembers which range it was for, so
 * the page never goes blank and never shows a range's numbers as another's.
 */
function useUsage(days: UsageDays) {
  // A failure belongs to the range that asked for it, so switching ranges starts afresh
  const [failed, setFailed] = useState<{ days: UsageDays; message: string } | null>(null)
  const fetcher = useCallback(async () => {
    try {
      const usage = await getUsage(days)
      // Only this range's failure, since an older range's response can arrive after it
      setFailed((last) => (last?.days === days ? null : last))
      return { days, usage }
    } catch (e) {
      setFailed({ days, message: errorMessage(e) })
      throw e
    }
  }, [days])
  const { data, refresh } = usePolling<Fetched>(fetcher, POLL_MS)

  // A chosen range loads now rather than at the next poll, which can be 30 seconds away.
  // The first load is usePolling's own.
  const polled = useRef(days)
  useEffect(() => {
    if (polled.current === days) return
    polled.current = days
    refresh()
  }, [days, refresh])

  const error = failed?.days === days ? failed.message : null
  // The numbers on the page are the last range's until this one's arrive. A failure shows
  // the retry instead, as it does when the range never loads.
  const loading = data !== null && data.days !== days && error === null

  return { usage: data?.usage ?? null, loading, error, refresh }
}

export function Usage() {
  const [days, setDays] = useState<UsageDays>(USAGE_DAYS[0].value)
  const { usage, loading, error, refresh } = useUsage(days)

  return (
    <PageLayout
      title="Usage"
      subtitle={
        loading ? (
          <span role="status">
            <LoadingDots label={`Loading the last ${days} days`} />
          </span>
        ) : (
          'The tokens your tasks and chats used.'
        )
      }
      actions={
        <SegmentedControl
          label="Range"
          options={USAGE_DAYS}
          value={days}
          // The last range's numbers stay on the page until the new range loads
          onChange={setDays}
        />
      }
    >
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!usage && !error && <Skeleton className="h-64" />}
      {usage && (
        <div
          aria-busy={loading}
          className={cn('flex flex-col gap-6 transition-opacity', loading && 'opacity-60')}
        >
          <Card>
            <CardHeader>
              <CardDescription>Total tokens used</CardDescription>
              <CardTitle className="text-3xl tabular-nums">
                {formatTokens(usage.total_tokens)}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              Over every task run and chat reply since you started using Capri: the tokens that came
              in, and the ones that went out.
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Per day</CardTitle>
            </CardHeader>
            <CardContent>
              <UsageChart days={usage.days} />
            </CardContent>
          </Card>
        </div>
      )}
    </PageLayout>
  )
}
