import { request } from './client'

/** A day's tokens, from its task runs and from its chats. */
export interface DayUsage {
  /** The day in UTC, as YYYY-MM-DD. */
  date: string
  input_tokens: number
  output_tokens: number
  /** The same tokens, split by where they were used. */
  task_tokens: number
  chat_tokens: number
}

/** The tokens a day used, which is what the chart's bars are. */
export const dayTotal = (day: DayUsage) => day.input_tokens + day.output_tokens

export interface Usage {
  /** Oldest first, including the days with no use. */
  days: DayUsage[]
  /** Every token used so far, whatever the range. */
  total_tokens: number
}

export type UsageDays = 7 | 14 | 30

export const USAGE_DAYS: { value: UsageDays; label: string }[] = [
  { value: 7, label: '7 days' },
  { value: 14, label: '14 days' },
  { value: 30, label: '30 days' },
]

export const getUsage = (days: UsageDays) => request<Usage>(`/usage?days=${days}`)
