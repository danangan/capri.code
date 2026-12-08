import type { SettingsPage } from '@/hooks/useHashRoute'

/** In the menu's order. */
export const SETTINGS_LABELS: Record<SettingsPage, string> = {
  general: 'General',
  'api-integrations': 'API integrations',
}

export const SETTINGS_PAGES = Object.keys(SETTINGS_LABELS) as SettingsPage[]
