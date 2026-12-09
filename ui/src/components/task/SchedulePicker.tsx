import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { describeCron, LAST_DAY, toCron, WEEKDAYS, type Frequency, type Schedule } from '@/lib/schedule'
import { SegmentedControl } from '@/components/common/SegmentedControl'

const FREQUENCIES: { value: Frequency; label: string }[] = [
  { value: 'minutes', label: 'Minutes' },
  { value: 'hourly', label: 'Hourly' },
  { value: 'daily', label: 'Daily' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
]

const INTERVALS = [1, 5, 10, 15, 20, 30]
const MINUTES = Array.from({ length: 12 }, (_, i) => i * 5)
const MONTH_DAYS = Array.from({ length: 28 }, (_, i) => String(i + 1))
const WEEK = [1, 2, 3, 4, 5, 6, 0]

interface Props {
  value: Schedule
  timezone: string
  onChange: (value: Schedule) => void
}

export function SchedulePicker({ value, timezone, onChange }: Props) {
  const update = (change: Partial<Schedule>) => onChange({ ...value, ...change })

  function toggleWeekday(day: number) {
    const weekdays = value.weekdays.includes(day)
      ? value.weekdays.filter((d) => d !== day)
      : [...value.weekdays, day]
    // It needs at least one
    if (weekdays.length > 0) update({ weekdays })
  }

  return (
    <div className="grid gap-4">
      <SegmentedControl
        fill
        label="Frequency"
        options={FREQUENCIES}
        value={value.frequency}
        onChange={(frequency) => update({ frequency })}
      />
      {value.frequency === 'weekly' && (
        <div role="group" aria-label="Days" className="flex flex-wrap gap-1">
          {WEEK.map((day) => {
            const selected = value.weekdays.includes(day)
            return (
              <Button
                key={day}
                type="button"
                size="sm"
                variant={selected ? 'default' : 'outline'}
                className="flex-1 px-1"
                aria-label={WEEKDAYS[day]}
                aria-pressed={selected}
                onClick={() => toggleWeekday(day)}
              >
                {WEEKDAYS[day].slice(0, 3)}
              </Button>
            )
          })}
        </div>
      )}
      <div className="flex flex-wrap gap-4">
        {value.frequency === 'monthly' && (
          <div className="grid gap-2">
            <Label htmlFor="schedule-day">Day</Label>
            <NativeSelect
              id="schedule-day"
              value={value.monthDay}
              onChange={(e) => update({ monthDay: e.target.value })}
            >
              {MONTH_DAYS.map((day) => (
                <option key={day}>{day}</option>
              ))}
              <option value={LAST_DAY}>Last day</option>
            </NativeSelect>
          </div>
        )}
        {value.frequency === 'minutes' ? (
          <div className="grid gap-2">
            <Label htmlFor="schedule-interval">Every</Label>
            <NativeSelect
              id="schedule-interval"
              value={value.interval}
              onChange={(e) => update({ interval: Number(e.target.value) })}
            >
              {INTERVALS.map((interval) => (
                <option key={interval} value={interval}>
                  {interval === 1 ? 'minute' : `${interval} minutes`}
                </option>
              ))}
            </NativeSelect>
          </div>
        ) : value.frequency === 'hourly' ? (
          <div className="grid gap-2">
            <Label htmlFor="schedule-minute">Minutes past the hour</Label>
            <NativeSelect
              id="schedule-minute"
              value={value.minute}
              onChange={(e) => update({ minute: Number(e.target.value) })}
            >
              {MINUTES.map((minute) => (
                <option key={minute} value={minute}>
                  :{String(minute).padStart(2, '0')}
                </option>
              ))}
            </NativeSelect>
          </div>
        ) : (
          <div className="grid gap-2">
            <Label htmlFor="schedule-time">Time</Label>
            <Input
              id="schedule-time"
              type="time"
              className="w-fit"
              value={value.time}
              onChange={(e) => update({ time: e.target.value })}
              required
            />
          </div>
        )}
      </div>
      {(value.frequency === 'minutes' || value.frequency === 'hourly' || value.time) && (
        <p className="text-muted-foreground text-sm">
          {describeCron(toCron(value))} ({timezone})
        </p>
      )}
    </div>
  )
}
