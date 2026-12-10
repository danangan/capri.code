import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { describeCron, toCron, WEEKDAYS, type Frequency, type Schedule } from '@/lib/schedule'
import { SegmentedControl } from '@/components/common/SegmentedControl'

const FREQUENCIES: { value: Frequency; label: string }[] = [
  { value: 'minutes', label: 'Minutes' },
  { value: 'hours', label: 'Hours' },
  { value: 'daily', label: 'Daily' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'biweekly', label: 'Biweekly' },
]

const PRESETS: { label: string; schedule: Schedule }[] = [
  { label: 'Every 15 minutes', schedule: { frequency: 'minutes', interval: 15, hours: 3, time: '09:00', weekdays: [1] } },
  { label: 'Every hour', schedule: { frequency: 'hours', interval: 15, hours: 1, time: '09:00', weekdays: [1] } },
  { label: 'Daily at 09:00', schedule: { frequency: 'daily', interval: 15, hours: 3, time: '09:00', weekdays: [1] } },
  { label: 'Biweekly on Monday 09:00', schedule: { frequency: 'biweekly', interval: 15, hours: 3, time: '09:00', weekdays: [1] } },
]

const INTERVALS = [1, 5, 10, 15, 20, 30, 60]
const HOUR_INTERVALS = [1, 2, 3, 4, 6, 8, 12]
const WEEK = [1, 2, 3, 4, 5, 6, 0]

interface Props {
  value: Schedule
  timezone: string
  onChange: (value: Schedule) => void
}

export function SchedulePicker({ value, timezone, onChange }: Props) {
  const presetIndex = PRESETS.findIndex(
    (preset) => JSON.stringify(preset.schedule) === JSON.stringify(value),
  )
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
      <div className="grid gap-2">
        <Label>Preset</Label>
        <NativeSelect
          id="schedule-preset"
          value={presetIndex >= 0 ? String(presetIndex) : ''}
          onChange={(e) => {
            const preset = PRESETS[Number(e.target.value)]
            if (preset) onChange(preset.schedule)
          }}
        >
          <option value="">Custom…</option>
          {PRESETS.map((preset, index) => (
            <option key={preset.label} value={index}>
              {preset.label}
            </option>
          ))}
        </NativeSelect>
      </div>
      <SegmentedControl
        fill
        label="Frequency"
        options={FREQUENCIES}
        value={value.frequency}
        onChange={(frequency) => update({ frequency })}
      />
      {(value.frequency === 'weekly' || value.frequency === 'biweekly') && (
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
        ) : value.frequency === 'hours' ? (
          <div className="grid gap-2">
            <Label htmlFor="schedule-hours">Every</Label>
            <NativeSelect
              id="schedule-hours"
              value={value.hours}
              onChange={(e) => update({ hours: Number(e.target.value) })}
            >
              {HOUR_INTERVALS.map((hours) => (
                <option key={hours} value={hours}>
                  {hours === 1 ? 'hour' : `${hours} hours`}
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
      <p className="text-muted-foreground text-sm">
        {describeCron(toCron(value))} ({timezone})
      </p>
    </div>
  )
}
