import { type DayUsage, dayTokens, TOKEN_KIND_TITLES as KIND_TITLES, type TokenKind } from '@/api'
import { formatTokens } from '@/lib/tokens'
import { cn } from '@/lib/utils'

interface Props {
  days: DayUsage[]
  kind: TokenKind
}

/** In stacking order, bottom first. Text stays in the text colours; the swatch carries the series. */
const SERIES = [
  { key: 'tasks', label: 'Tasks', className: 'bg-chart-tasks' },
  { key: 'chats', label: 'Chats', className: 'bg-chart-chats' },
] as const

const utc = (date: string) => new Date(`${date}T00:00:00Z`)

/** The day as the chart's label: Mon 8 for a week, Dec 8 for longer ranges. */
const shortDate = (date: string, week: boolean) =>
  utc(date).toLocaleDateString(
    undefined,
    week
      ? { weekday: 'short', day: 'numeric', timeZone: 'UTC' }
      : { month: 'short', day: 'numeric', timeZone: 'UTC' },
  )

/** The whole date, for the bar's tooltip. */
const fullDate = (date: string) =>
  utc(date).toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  })

const describe = (day: DayUsage, kind: TokenKind) => {
  const tokens = dayTokens(day, kind)
  const split = `tasks ${formatTokens(tokens.tasks)}, chats ${formatTokens(tokens.chats)}`
  return `${fullDate(day.date)}: ${formatTokens(tokens.total)} (${kind === 'all' ? `${split}; ${formatTokens(day.input_tokens)} in, ${formatTokens(day.output_tokens)} out` : split})`
}

/** A day with a few tokens still gets a bar you can see. */
const MIN_HEIGHT = 0.02
/** A day with no use keeps its place on the axis, as a line rather than a bar. */
const ZERO_HEIGHT = '2px'

/**
 * A bar for each day, oldest first, as tall as the tokens' share of the range's busiest
 * day, split into tasks and chats. The days with no use sit on the axis rather than leaving a gap.
 */
export function UsageChart({ days, kind }: Props) {
  const tokens = days.map((day) => dayTokens(day, kind))
  const totals = tokens.map((day) => day.total)
  const most = Math.max(...totals, 0)
  const week = days.length <= 7
  // A month of days needs room, so only a week or two labels each one
  const everyDay = days.length <= 14

  return (
    <figure className="grid gap-3">
      <ul className="text-muted-foreground flex gap-4 text-xs" aria-label="Legend">
        {SERIES.map((series) => (
          <li key={series.key} className="flex items-center gap-1.5">
            <span aria-hidden className={cn('size-2.5 rounded-sm', series.className)} />
            {series.label}
          </li>
        ))}
      </ul>
      <div
        className="flex h-48 items-end gap-1"
        role="img"
        aria-label={`${KIND_TITLES[kind]} per day. ${days.map((day) => describe(day, kind)).join('. ')}`}
      >
        {days.map((day, index) => {
          const total = totals[index]
          const split = tokens[index]
          const height =
            total === 0 || most === 0 ? ZERO_HEIGHT : `${Math.max(total / most, MIN_HEIGHT) * 100}%`
          const parts = SERIES.filter((series) => split[series.key] > 0)
          // Without the split, as from an older backend, the bar is still drawn whole
          const segments = parts.length > 0 ? parts : [SERIES[0]]
          return (
            <div key={day.date} className="group relative flex h-full flex-1 flex-col justify-end">
              {total === 0 ? (
                <div aria-hidden className="bg-border w-full" style={{ height }} />
              ) : (
                // Top segment first, so the column stacks bottom-up; a 2px gap keeps segments apart
                <div aria-hidden className="flex w-full flex-col-reverse gap-0.5" style={{ height }}>
                  {segments.map((series, i) => (
                    <div
                      key={series.key}
                      className={cn(
                        'w-full opacity-85 transition-opacity group-hover:opacity-100',
                        series.className,
                        i === segments.length - 1 && 'rounded-t-sm',
                      )}
                      style={{ flexGrow: parts.length > 0 ? split[series.key] : 1, flexBasis: 0 }}
                    />
                  ))}
                </div>
              )}
              <span className="bg-foreground text-background pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 rounded-md px-2 py-1 text-xs whitespace-nowrap group-hover:block">
                <span className="font-medium">
                  {fullDate(day.date)} · {formatTokens(total)}
                </span>
                {total > 0 && (
                  <>
                    <br />
                    Tasks {formatTokens(split.tasks)} · Chats {formatTokens(split.chats)}
                    {kind === 'all' && (
                      <>
                        <br />
                        {formatTokens(day.input_tokens)} in · {formatTokens(day.output_tokens)} out
                      </>
                    )}
                  </>
                )}
              </span>
            </div>
          )
        })}
      </div>
      {everyDay ? (
        <div className="text-muted-foreground flex gap-1 text-xs tabular-nums">
          {days.map((day) => (
            <span key={day.date} className="flex-1 truncate text-center">
              {shortDate(day.date, week)}
            </span>
          ))}
        </div>
      ) : (
        // A month's labels would overlap, so only the range's ends are labelled; the last is today
        <div className="text-muted-foreground flex justify-between text-xs tabular-nums">
          <span>{shortDate(days[0].date, week)}</span>
          <span>{shortDate(days[days.length - 1].date, week)}</span>
        </div>
      )}
      <figcaption className="text-muted-foreground text-center text-xs">
        {KIND_TITLES[kind]} per day, in UTC. Each day counts the runs and the chats that started on it.
      </figcaption>
    </figure>
  )
}
