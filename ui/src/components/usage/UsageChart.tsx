import { type DayUsage, dayTotal } from '@/api'
import { formatTokens } from '@/lib/tokens'
import { cn } from '@/lib/utils'

interface Props {
  days: DayUsage[]
}

/** The day as the chart's label: 7 for a week, then Dec 4. */
function shortDate(date: string, withMonth: boolean) {
  const day = new Date(`${date}T00:00:00Z`)
  return withMonth
    ? day.toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' })
    : String(day.getUTCDate())
}

/** The whole date, for the bar's tooltip. */
const fullDate = (date: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  })

/** A day with a few tokens still gets a bar you can see. */
const MIN_HEIGHT = 0.02
/** A day with no use keeps its place on the axis, as a line rather than a bar. */
const ZERO_HEIGHT = '2px'

/**
 * A bar for each day, oldest first, as tall as the tokens' share of the range's busiest
 * day. The days with no use sit on the axis rather than leaving a gap.
 */
export function UsageChart({ days }: Props) {
  const totals = days.map(dayTotal)
  const most = Math.max(...totals, 0)
  // A month of days needs room, so only a week or two labels each one
  const everyDay = days.length <= 14

  return (
    <figure className="grid gap-2">
      <div
        className="flex h-48 items-end gap-1"
        role="img"
        aria-label={`Tokens per day: ${days.map((day) => `${fullDate(day.date)} ${formatTokens(dayTotal(day))}`).join(', ')}`}
      >
        {days.map((day, index) => {
          const total = totals[index]
          const height =
            total === 0 || most === 0 ? ZERO_HEIGHT : `${Math.max(total / most, MIN_HEIGHT) * 100}%`
          return (
            <div key={day.date} className="group relative flex h-full flex-1 flex-col justify-end">
              <div
                aria-hidden
                className={cn(
                  'w-full rounded-t-sm transition-colors',
                  total === 0 ? 'bg-border' : 'bg-brand/80 group-hover:bg-brand',
                )}
                style={{ height }}
              />
              <span className="bg-foreground text-background pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 rounded-md px-2 py-1 text-xs whitespace-nowrap group-hover:block">
                {fullDate(day.date)} · {formatTokens(total)}
              </span>
            </div>
          )
        })}
      </div>
      <div className="text-muted-foreground flex gap-1 text-xs tabular-nums">
        {days.map((day, index) => {
          // The last day is today, and a month's labels would overlap
          const labelled = everyDay || index === days.length - 1 || index === 0
          return (
            <span key={day.date} className="flex-1 text-center">
              {labelled ? shortDate(day.date, days.length > 7) : ''}
            </span>
          )
        })}
      </div>
      <figcaption className="text-muted-foreground text-center text-xs">
        Tokens per day, in UTC. Each day counts the runs and the chats that started on it.
      </figcaption>
    </figure>
  )
}
