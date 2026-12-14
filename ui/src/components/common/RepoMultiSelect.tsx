import { ChevronDown, FolderGit2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { listRepos, type Repository } from '@/api'
import { InfoHint } from './InfoHint'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { usePolling } from '@/hooks/usePolling'
import { cn } from '@/lib/utils'
import { SettingsLink } from './SettingsLink'

interface Props {
  label?: string
  value: Repository[]
  onChange: (repos: Repository[]) => void
  /** Hides the label and sizes the trigger to its content, e.g. for a toolbar. */
  compact?: boolean
  /** Disables the control while a change is being saved. */
  disabled?: boolean
  /** Behind an (i) beside it while repositories can be chosen, in place of the GitHub messages. */
  hint?: ReactNode
}

// The API's message when GitHub isn't set up, which Retry can't fix
const GITHUB_NOT_SET_UP = /Set up GitHub/

const matches = (value: string, search: string) =>
  value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0

/** Multi-select: picking a repository toggles it and keeps the list open. Selected
 * repositories are listed first, in the order from when the list opened, so rows don't
 * move while the user is picking. */
export function RepoMultiSelect({
  label = 'Repositories',
  value,
  onChange,
  compact = false,
  disabled = false,
  hint,
}: Props) {
  const { data: repos, error, refresh } = usePolling(listRepos, null)
  const [open, setOpen] = useState(false)
  const [pinned, setPinned] = useState<Set<string>>(new Set())
  const empty = repos?.length === 0 && value.length === 0
  const selected = new Set(value.map((r) => r.full_name))

  function toggle(repo: Repository) {
    onChange(
      selected.has(repo.full_name)
        ? value.filter((r) => r.full_name !== repo.full_name)
        : [...value, repo],
    )
  }

  function changeOpen(open: boolean) {
    if (open) setPinned(new Set(selected))
    setOpen(open)
  }

  // Selected ones that aren't listed anymore can still be removed
  const listed = new Set((repos ?? []).map((r) => r.full_name))
  const all = [...value.filter((r) => !listed.has(r.full_name)), ...(repos ?? [])]
  const ordered = [
    ...all.filter((r) => pinned.has(r.full_name)),
    ...all.filter((r) => !pinned.has(r.full_name)),
  ]

  const summary =
    value.length === 0
      ? compact
        ? 'No repository'
        : 'Select repositories'
      : value.length === 1
        ? value[0].full_name
        : `${value.length} repositories`

  return (
    <div className={cn('grid min-w-0', compact ? 'gap-1' : 'gap-2')}>
      <Label htmlFor="repos" className={cn(compact && 'sr-only')}>
        {label}
      </Label>
      <div className="flex min-w-0 items-center gap-0.5">
        <Popover open={open} onOpenChange={changeOpen}>
          <PopoverTrigger asChild>
            <Button
              id="repos"
              type="button"
              variant={compact ? 'ghost' : 'outline'}
              size={compact ? 'sm' : 'default'}
              role="combobox"
              aria-expanded={open}
              disabled={empty || disabled}
              aria-busy={disabled || undefined}
              title={value.length > 1 ? value.map((r) => r.full_name).join('\n') : undefined}
              className={cn(
                'min-w-0 justify-between font-normal',
                compact ? 'text-muted-foreground max-w-64 justify-self-start' : 'border-control w-full',
                value.length === 0 && 'text-muted-foreground',
              )}
            >
              {compact && <FolderGit2 />}
              <span className="truncate">{summary}</span>
              <ChevronDown className="text-muted-foreground" />
            </Button>
          </PopoverTrigger>
          <PopoverContent
            align="start"
            className={cn('p-0', compact ? 'w-72' : 'w-(--radix-popover-trigger-width)')}
          >
            <Command filter={matches} label={label}>
              <CommandInput placeholder="Search repositories…" />
              <CommandList>
                <CommandEmpty>No matches.</CommandEmpty>
                <CommandGroup>
                  {ordered.map((repo) => (
                    <CommandItem
                      key={repo.full_name}
                      value={repo.full_name}
                      data-checked={selected.has(repo.full_name)}
                      onSelect={() => toggle(repo)}
                    >
                      <Checkbox
                        checked={selected.has(repo.full_name)}
                        className="pointer-events-none"
                        tabIndex={-1}
                      />
                      <span className="min-w-0 break-all">{repo.full_name}</span>
                    </CommandItem>
                  ))}
                </CommandGroup>
              </CommandList>
            </Command>
          </PopoverContent>
        </Popover>
        {hint && !error && !empty && <InfoHint label="About repositories">{hint}</InfoHint>}
      </div>
      {error && GITHUB_NOT_SET_UP.test(error) ? (
        <p className={cn('text-muted-foreground', compact ? 'px-2.5 text-xs' : 'text-sm')}>
          Connect GitHub to choose repositories. <SettingsLink />
        </p>
      ) : empty && !error ? (
        <p className={cn('text-muted-foreground', compact ? 'px-2.5 text-xs' : 'text-sm')}>
          No repositories found for this GitHub account. Check your token&apos;s repository access.
        </p>
      ) : error ? (
        <div
          className={cn('text-destructive flex items-center justify-between gap-2', compact ? 'text-xs' : 'text-sm')}
          role="alert"
        >
          <span className="min-w-0 break-words">{error}</span>
          <Button type="button" variant="outline" size="sm" onClick={refresh}>
            Retry
          </Button>
        </div>
      ) : null}
    </div>
  )
}
