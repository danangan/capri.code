export type Frequency = 'minutes' | 'hours' | 'daily' | 'weekly' | 'biweekly'

export interface Schedule {
  frequency: Frequency
  /** Every N minutes. Only for minutes. */
  interval: number
  /** Every N hours. Only for hours. */
  hours: number
  /** HH:MM. Not for minutes or hours. */
  time: string
  /** Cron weekdays, from 0 for Sunday. Only for weekly and biweekly. */
  weekdays: number[]
}

export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

const pad = (value: number | string) => String(value).padStart(2, '0')

export function toCron({ frequency, interval, hours, time, weekdays }: Schedule): string {
  if (frequency === 'minutes') return `*/${interval} * * * *`
  if (frequency === 'hours') return `0 */${hours} * * *`
  const [clockHours, minutes] = time.split(':').map(Number)
  if (frequency === 'biweekly') {
    // 0 9 * * 1/2 is capri's way of writing every 2 weeks on Monday
    return `${minutes} ${clockHours} * * ${[...weekdays][0] ?? 1}/2`
  }
  if (frequency === 'daily') return `${minutes} ${clockHours} * * *`
  return `${minutes} ${clockHours} * * ${[...weekdays].sort().join(',')}`
}

const CRON = /^(\d+|\*|\*\/\d+) (\*|\d+|\*\/\d+) (\*|\d+) \* (\*|[0-6](?:,[0-6])*|[0-6]\/\d+)$/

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
    // Every hour on the hour. Other "hourly at :MM" schedules stay raw cron.
    if (minute === '0') return { ...defaults, frequency: 'hours', hours: 1 }
    return null
  }
  if (hour.startsWith('*/')) {
    if (minute !== '0' || monthDay !== '*' || weekdays !== '*') return null
    return { ...defaults, frequency: 'hours', hours: Number(hour.slice(2)) }
  }
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return null
  const time = `${pad(hour)}:${pad(minute)}`
  if (monthDay === '*' && weekdays === '*') return { ...defaults, frequency: 'daily', time }
  if (monthDay !== '*') return null
  if (/^\d+\/\d+$/.test(weekdays)) {
    const [day, step] = weekdays.split('/').map(Number)
    if (step !== 2) return null
    return { ...defaults, frequency: 'biweekly', time, weekdays: [day] }
  }
  if (weekdays === '*') return null
  return { ...defaults, frequency: 'weekly', time, weekdays: weekdays.split(',').map(Number) }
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
  if (hour.startsWith('*/')) {
    if (minute !== '0' || monthDay !== '*' || weekdays !== '*') return cron
    const interval = Number(hour.slice(2))
    return interval === 1 ? 'Every hour' : `Every ${interval} hours`
  }
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return cron
  const time = `${pad(hour)}:${pad(minute)}`
  if (monthDay === '*' && weekdays === '*') return `Every day at ${time}`
  if (monthDay !== '*') return cron
  if (/^\d+\/\d+$/.test(weekdays)) {
    const [day, step] = weekdays.split('/').map(Number)
    if (step === 2) return `Every 2 weeks on ${WEEKDAYS[day]} at ${time}`
    return cron
  }
  if (weekdays === '*') return cron
  // Starts on Monday, like the form
  const names = weekdays
    .split(',')
    .map(Number)
    .sort((a, b) => ((a + 6) % 7) - ((b + 6) % 7))
    .map((day) => WEEKDAYS[day])
  return `Every ${names.join(', ')} at ${time}`
}
