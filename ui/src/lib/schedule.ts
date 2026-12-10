export type Frequency = 'minutes' | 'hours' | 'daily' | 'weekly'

export interface Schedule {
  frequency: Frequency
  /** Every N minutes. Only for minutes. */
  interval: number
  /** Every N hours. Only for hours. */
  hours: number
  /** HH:MM. Not for minutes or hours. */
  time: string
  /** Cron weekdays, from 0 for Sunday. Only for weekly. */
  weekdays: number[]
}

export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

const pad = (value: number | string) => String(value).padStart(2, '0')

export function toCron({ frequency, interval, hours, time, weekdays }: Schedule): string {
  if (frequency === 'minutes') return `*/${interval} * * * *`
  if (frequency === 'hours') return `0 */${hours} * * *`
  const [clockHours, minutes] = time.split(':').map(Number)
  if (frequency === 'daily') return `${minutes} ${clockHours} * * *`
  return `${minutes} ${clockHours} * * ${[...weekdays].sort().join(',')}`
}

const CRON = /^(\d+|\*|\*\/\d+) (\*|\d+|\*\/\d+) \* \* (\*|[0-6](?:,[0-6])*)$/

/** Returns null for schedules the form can't create, such as some from the API. */
export function fromCron(cron: string, defaults: Schedule): Schedule | null {
  const match = cron.match(CRON)
  if (!match) return null
  const [, minute, hour, weekdays] = match
  if (hour === '*') {
    if (weekdays !== '*') return null
    if (minute === '*') return { ...defaults, frequency: 'minutes', interval: 1 }
    if (minute.startsWith('*/')) {
      return { ...defaults, frequency: 'minutes', interval: Number(minute.slice(2)) }
    }
    // Every hour on the hour. Other "hourly at :MM" schedules stay raw cron.
    if (minute === '0') return { ...defaults, frequency: 'hours', hours: 1 }
    return null
  }
  if (hour.startsWith('*/')) {
    if (minute !== '0' || weekdays !== '*') return null
    return { ...defaults, frequency: 'hours', hours: Number(hour.slice(2)) }
  }
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return null
  const time = `${pad(hour)}:${pad(minute)}`
  if (weekdays === '*') return { ...defaults, frequency: 'daily', time }
  return { ...defaults, frequency: 'weekly', time, weekdays: weekdays.split(',').map(Number) }
}

/** Returns schedules the form can't create, such as ones from the API, as cron. */
export function describeCron(cron: string): string {
  const match = cron.match(CRON)
  if (!match) return cron
  const [, minute, hour, weekdays] = match
  if (hour === '*') {
    if (weekdays !== '*') return cron
    if (minute === '*') return 'Every minute'
    if (minute.startsWith('*/')) {
      const interval = Number(minute.slice(2))
      return interval === 1 ? 'Every minute' : `Every ${interval} minutes`
    }
    return `Every hour at :${pad(minute)}`
  }
  if (hour.startsWith('*/')) {
    if (minute !== '0' || weekdays !== '*') return cron
    const interval = Number(hour.slice(2))
    return interval === 1 ? 'Every hour' : `Every ${interval} hours`
  }
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return cron
  const time = `${pad(hour)}:${pad(minute)}`
  if (weekdays === '*') return `Every day at ${time}`
  const days = new Set(weekdays.split(',').map(Number))
  if (days.size === 7) return `Every day at ${time}`
  if (days.size === 5 && [1, 2, 3, 4, 5].every((day) => days.has(day))) return `Every weekday at ${time}`
  // Starts on Monday, like the form
  const names = [...days].sort((a, b) => ((a + 6) % 7) - ((b + 6) % 7)).map((day) => WEEKDAYS[day])
  return `Every ${names.join(', ')} at ${time}`
}

/**
 * When an interval schedule starts. Steps count from minute :00 and from 00:00, as in
 * cron, not from when the task is saved.
 */
export function describeRunTimes({ frequency, interval }: Schedule): string | null {
  if (frequency === 'minutes') return interval === 1 ? null : 'Starting from :00'
  if (frequency === 'hours') return 'Starting from 00:00'
  return null
}
