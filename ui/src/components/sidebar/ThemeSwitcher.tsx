import { Monitor, Moon, Sun, type LucideIcon } from 'lucide-react'
import { useSyncExternalStore } from 'react'
import { Button } from '@/components/ui/button'
import { getTheme, setTheme, subscribeToTheme, type Theme } from '@/lib/theme'

const THEMES: { value: Theme; label: string; Icon: LucideIcon }[] = [
  { value: 'system', label: 'System theme', Icon: Monitor },
  { value: 'light', label: 'Light theme', Icon: Sun },
  { value: 'dark', label: 'Dark theme', Icon: Moon },
]

export function ThemeSwitcher() {
  const theme = useSyncExternalStore(subscribeToTheme, getTheme)

  return (
    <div role="group" aria-label="Theme" className="flex items-center gap-1">
      <span className="mr-auto text-sm">Theme</span>
      {THEMES.map(({ value, label, Icon }) => (
        <Button
          key={value}
          size="icon-sm"
          variant="ghost"
          className="text-muted-foreground hover:bg-sidebar-accent dark:hover:bg-sidebar-accent aria-pressed:border-highlight aria-pressed:bg-sidebar-accent aria-pressed:text-sidebar-accent-foreground"
          aria-label={label}
          title={label}
          aria-pressed={value === theme}
          onClick={() => setTheme(value)}
        >
          <Icon />
        </Button>
      ))}
    </div>
  )
}
