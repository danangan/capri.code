import { settingsPageHref, type SettingsPage } from "@/hooks/useHashRoute";
import { SETTINGS_LABELS, SETTINGS_PAGES } from "@/lib/settings";
import { cn } from "@/lib/utils";

export function SettingsNav({ page }: { page: SettingsPage }) {
  return (
    <nav aria-label="Settings" className="flex gap-1 border-b">
      {SETTINGS_PAGES.map((each) => (
        <a
          key={each}
          href={settingsPageHref(each)}
          aria-current={each === page ? "page" : undefined}
          className={cn(
            "text-muted-foreground hover:text-foreground -mb-px border-b-2 border-transparent px-3 py-2 text-sm",
            each === page && "border-highlight text-foreground",
          )}
        >
          {SETTINGS_LABELS[each]}
        </a>
      ))}
    </nav>
  );
}
