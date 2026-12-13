import { Button } from '@/components/ui/button'

/** The id of a settings card, from its title, so the sections list can scroll to it. */
export const settingsSectionId = (title: string) =>
  `settings-${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`

/** Buttons, not links: the app routes by the URL's hash, which an anchor would change. */
export function SettingsSections({ titles }: { titles: string[] }) {
  return (
    <nav aria-label="Sections" className="flex flex-wrap gap-1">
      {titles.map((title) => (
        <Button
          key={title}
          type="button"
          variant="ghost"
          size="sm"
          className="text-muted-foreground"
          onClick={() =>
            document.getElementById(settingsSectionId(title))?.scrollIntoView({ behavior: 'smooth' })
          }
        >
          {title}
        </Button>
      ))}
    </nav>
  )
}
