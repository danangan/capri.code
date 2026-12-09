import type { SettingsPage } from '@/hooks/useHashRoute'

/** In the menu's order. */
export const SETTINGS_LABELS: Record<SettingsPage, string> = {
  general: 'General',
  'api-integrations': 'API integrations',
  secrets: 'Secrets',
}

export const SETTINGS_PAGES = Object.keys(SETTINGS_LABELS) as SettingsPage[]

/** A context window, as typed: a whole number of tokens */
export const validTokens = (tokens: string) => /^[1-9]\d*$/.test(tokens.trim())
