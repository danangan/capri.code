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
  task_input_tokens: number
  task_output_tokens: number
  chat_input_tokens: number
  chat_output_tokens: number
}

/** Which tokens the page counts: both directions, or only those sent or received. */
export type TokenKind = 'all' | 'input' | 'output'

export const TOKEN_KINDS: { value: TokenKind; label: string }[] = [
  { value: 'all', label: 'All tokens' },
  { value: 'input', label: 'Input tokens' },
  { value: 'output', label: 'Output tokens' },
]

/** What the page counts, as its headings start. */
export const TOKEN_KIND_TITLES: Record<TokenKind, string> = {
  all: 'Tokens',
  input: 'Input tokens',
  output: 'Output tokens',
}

/** A day's tokens of a kind, and how many of them tasks and chats used. */
export function dayTokens(day: DayUsage, kind: TokenKind) {
  switch (kind) {
    case 'input':
      return { total: day.input_tokens, tasks: day.task_input_tokens, chats: day.chat_input_tokens }
    case 'output':
      return { total: day.output_tokens, tasks: day.task_output_tokens, chats: day.chat_output_tokens }
    default:
      return { total: day.input_tokens + day.output_tokens, tasks: day.task_tokens, chats: day.chat_tokens }
  }
}

export interface Usage {
  /** Oldest first, including the days with no use. */
  days: DayUsage[]
  /** Every token used so far, whatever the range. */
  total_tokens: number
}

export type UsageDays = 7 | 14 | 30

export const USAGE_DAYS: { value: UsageDays; label: string }[] = [
  { value: 7, label: 'Last 7 days' },
  { value: 14, label: 'Last 14 days' },
  { value: 30, label: 'Last 30 days' },
]

export const getUsage = (days: UsageDays) => request<Usage>(`/usage?days=${days}`)
