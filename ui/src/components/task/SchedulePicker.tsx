import { CalendarClock } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { describeCron, describeRunTimes, toCron, WEEKDAYS, type Frequency, type Schedule } from '@/lib/schedule'
import { cn } from '@/lib/utils'

const FREQUENCIES: { value: Frequency; label: string }[] = [
  { value: 'minutes', label: 'Every few minutes' },
  { value: 'hours', label: 'Every few hours' },
  { value: 'daily', label: 'Every day' },
  { value: 'weekly', label: 'Every week' },
]

const INTERVALS = [1, 5, 10, 15, 20, 30]
const HOUR_INTERVALS = [1, 2, 3, 4, 6, 8, 12]
// Starts on Monday
const WEEK = [1, 2, 3, 4, 5, 6, 0]
const WEEKDAYS_ONLY = [1, 2, 3, 4, 5]

// A saved schedule may use a step the list doesn't offer
const withValue = (options: number[], value: number) =>
  options.includes(value) ? options : [...options, value].sort((a, b) => a - b)

interface Props {
  value: Schedule
  timezone: string
  onChange: (value: Schedule) => void
}

export function SchedulePicker({ value, timezone, onChange }: Props) {
  const runTimes = describeRunTimes(value)
  const update = (change: Partial<Schedule>) => onChange({ ...value, ...change })
  const { frequency } = value
  const isWeekdaysOnly =
    value.weekdays.length === WEEKDAYS_ONLY.length && WEEKDAYS_ONLY.every((day) => value.weekdays.includes(day))

  function toggleWeekday(day: number) {
    const weekdays = value.weekdays.includes(day)
      ? value.weekdays.filter((d) => d !== day)
      : [...value.weekdays, day]
    // It needs at least one
    if (weekdays.length > 0) update({ weekdays })
  }

  return (
    <div className="grid gap-4">
      <div className="border-highlight/40 bg-highlight/5 flex items-start gap-3 rounded-lg border p-3" aria-live="polite">
        <CalendarClock aria-hidden className="text-highlight mt-0.5 size-4 shrink-0" />
        <div className="grid gap-0.5 text-sm">
          <span className="font-medium">{describeCron(toCron(value))}</span>
          {runTimes && <span className="text-muted-foreground">{runTimes}</span>}
          <span className="text-muted-foreground text-xs">{timezone} time</span>
        </div>
      </div>

      <div className="grid gap-2">
        <Label htmlFor="schedule-frequency">Repeats</Label>
        <NativeSelect
          id="schedule-frequency"
          containerClassName="w-full"
          value={frequency}
          onChange={(e) => update({ frequency: e.target.value as Frequency })}
        >
          {FREQUENCIES.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </NativeSelect>
      </div>

      {frequency === 'minutes' && (
        <div className="grid gap-2">
          <Label htmlFor="schedule-interval">Every</Label>
          <NativeSelect
            id="schedule-interval"
            containerClassName="w-full"
            value={value.interval}
            onChange={(e) => update({ interval: Number(e.target.value) })}
          >
            {withValue(INTERVALS, value.interval).map((interval) => (
              <option key={interval} value={interval}>
                {interval === 1 ? 'minute' : `${interval} minutes`}
              </option>
            ))}
          </NativeSelect>
        </div>
      )}

      {frequency === 'hours' && (
        <div className="grid gap-2">
          <Label htmlFor="schedule-hours">Every</Label>
          <NativeSelect
            id="schedule-hours"
            containerClassName="w-full"
            value={value.hours}
            onChange={(e) => update({ hours: Number(e.target.value) })}
          >
            {withValue(HOUR_INTERVALS, value.hours).map((hours) => (
              <option key={hours} value={hours}>
                {hours === 1 ? 'hour' : `${hours} hours`}
              </option>
            ))}
          </NativeSelect>
        </div>
      )}

      {frequency === 'weekly' && (
        <div className="grid gap-2">
          <div className="flex items-baseline justify-between">
            <Label asChild>
              <span id="schedule-days">Days</span>
            </Label>
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground text-xs underline-offset-2 hover:underline disabled:no-underline disabled:opacity-50"
              disabled={isWeekdaysOnly}
              onClick={() => update({ weekdays: WEEKDAYS_ONLY })}
            >
              Weekdays
            </button>
          </div>
          <div role="group" aria-labelledby="schedule-days" className="grid grid-cols-7 gap-1">
            {WEEK.map((day) => {
              const selected = value.weekdays.includes(day)
              return (
                <button
                  key={day}
                  type="button"
                  aria-label={WEEKDAYS[day]}
                  aria-pressed={selected}
                  className={cn(
                    'border-control bg-muted text-muted-foreground h-9 rounded-md border text-xs font-medium transition-colors',
                    'hover:text-foreground focus-visible:ring-ring-halo focus-visible:border-ring outline-none focus-visible:ring-3',
                    selected && 'border-highlight bg-highlight/15 text-foreground',
                  )}
                  onClick={() => toggleWeekday(day)}
                >
                  {WEEKDAYS[day].slice(0, 3)}
                </button>
              )
            })}
          </div>
        </div>
      )}

      {(frequency === 'daily' || frequency === 'weekly') && (
        <div className="grid gap-2">
          <Label htmlFor="schedule-time">Time</Label>
          <Input
            id="schedule-time"
            type="time"
            value={value.time}
            onChange={(e) => update({ time: e.target.value })}
            required
          />
        </div>
      )}
    </div>
  )
}
