export type Frequency = 'minutes' | 'hourly' | 'daily' | 'weekly' | 'monthly'

export interface Schedule {
  frequency: Frequency
  /** Only for hourly. */
  minute: number
  /** Every N minutes. Only for minutes. */
  interval: number
  /** HH:MM. Not for hourly or minutes. */
  time: string
  /** Cron weekdays, from 0 for Sunday. Only for weekly. */
  weekdays: number[]
  /** 1 to 28, or L for the last day. Only for monthly. */
  monthDay: string
}

export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

export const LAST_DAY = 'L'

const pad = (value: number | string) => String(value).padStart(2, '0')

export function toCron({ frequency, minute, interval, time, weekdays, monthDay }: Schedule): string {
  if (frequency === 'minutes') return `*/${interval} * * * *`
  if (frequency === 'hourly') return `${minute} * * * *`
  const [hours, minutes] = time.split(':').map(Number)
  switch (frequency) {
    case 'daily':
      return `${minutes} ${hours} * * *`
    case 'weekly':
      return `${minutes} ${hours} * * ${[...weekdays].sort().join(',')}`
    case 'monthly':
      return `${minutes} ${hours} ${monthDay} * *`
  }
}

const CRON = /^(\d+|\*|\*\/\d+) (\*|\d+) (\*|\d+|L) \* (\*|[0-6](?:,[0-6])*)$/

/** Returns null for schedules the form can't create, such as some from the API. */
export function fromCron(cron: string, defaults: Schedule): Schedule | null {
  const match = cron.match(CRON)
  if (!match) return null
  const [, minute, hour, monthDay, weekdays] = match
  if (hour === '*') {
    if (monthDay !== '*' || weekdays !== '*') return null
    if (minute === '*') return { ...defaults, frequency: 'minutes', interval: 1 }
    if (minute.startsWith('*/')) {
      return { ...defaults, frequency: 'minutes', interval: Number(minute.slice(2)) }
    }
    return { ...defaults, frequency: 'hourly', minute: Number(minute) }
  }
  // An interval minute only makes sense with every hour
  if (!/^\d+$/.test(minute)) return null
  const time = `${pad(hour)}:${pad(minute)}`
  if (monthDay === '*' && weekdays === '*') return { ...defaults, frequency: 'daily', time }
  if (monthDay === '*') {
    return { ...defaults, frequency: 'weekly', time, weekdays: weekdays.split(',').map(Number) }
  }
  if (weekdays !== '*' || (monthDay !== LAST_DAY && Number(monthDay) > 28)) return null
  return { ...defaults, frequency: 'monthly', time, monthDay }
}

/** Returns schedules the form can't create, such as ones from the API, as cron. */
export function describeCron(cron: string): string {
  const match = cron.match(CRON)
  if (!match) return cron
  const [, minute, hour, monthDay, weekdays] = match
  if (hour === '*') {
    if (monthDay !== '*' || weekdays !== '*') return cron
    if (minute === '*') return 'Every minute'
    if (minute.startsWith('*/')) {
      const interval = Number(minute.slice(2))
      return interval === 1 ? 'Every minute' : `Every ${interval} minutes`
    }
    return `Every hour at :${pad(minute)}`
  }
  if (!/^\d+$/.test(minute)) return cron
  const time = `${pad(hour)}:${pad(minute)}`
  if (monthDay === '*' && weekdays === '*') return `Every day at ${time}`
  if (monthDay === '*') {
    // Starts on Monday, like the form
    const names = weekdays
      .split(',')
      .map(Number)
      .sort((a, b) => ((a + 6) % 7) - ((b + 6) % 7))
      .map((day) => WEEKDAYS[day])
    return `Every ${names.join(', ')} at ${time}`
  }
  if (weekdays !== '*') return cron
  const day = monthDay === LAST_DAY ? 'the last day' : `day ${monthDay}`
  return `Every month on ${day} at ${time}`
}
