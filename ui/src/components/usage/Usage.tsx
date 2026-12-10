import { useEffect, useState } from 'react'
import { getUsage, type Usage, type UsageDays, USAGE_DAYS } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { SegmentedControl } from '@/components/common/SegmentedControl'
import { PageLayout } from '@/components/page/PageLayout'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { formatTokens } from '@/lib/tokens'
import { UsageChart } from './UsageChart'

/** A run or a reply changes it, so it doesn't need to be faster. */
const POLL_MS = 30_000

/** Keeps the last one while the next loads, so the page never goes blank. */
function useUsage(days: UsageDays) {
  const fetched = usePolling(() => getUsage(days), POLL_MS)
  const [kept, setKept] = useState<Usage | null>(null)
  const { data } = fetched

  useEffect(() => {
    if (data) setKept(data)
  }, [data])

  return { ...fetched, data: data ?? kept }
}

export function Usage() {
  const [days, setDays] = useState<UsageDays>(USAGE_DAYS[0].value)
  const { data, error, refresh } = useUsage(days)

  return (
    <PageLayout
      title="Usage"
      subtitle="The tokens your tasks and chats used."
      actions={
        <SegmentedControl
          label="Range"
          options={USAGE_DAYS}
          value={days}
          // The last one stays on the page until the new range loads
          onChange={setDays}
        />
      }
    >
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!data && !error && <Skeleton className="h-64" />}
      {data && (
        <>
          <Card>
            <CardHeader>
              <CardDescription>Total tokens used</CardDescription>
              <CardTitle className="text-3xl tabular-nums">
                {formatTokens(data.total_tokens)}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              Over every task run and chat reply since you started using capri: the tokens that came
              in, and the ones that went out.
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Per day</CardTitle>
            </CardHeader>
            <CardContent>
              <UsageChart days={data.days} />
            </CardContent>
          </Card>
        </>
      )}
    </PageLayout>
  )
}
