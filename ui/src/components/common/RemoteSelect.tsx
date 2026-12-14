import { ChevronDown } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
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
import { cn } from '@/lib/utils'

export interface SelectOption {
  value: string
  /** Shown when the option is selected */
  label: string
  /** Shown in the list, when it differs from the selected label */
  itemLabel?: string
  /** Options with the same group share a heading, in the order they first appear */
  group?: string
}

interface Props {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  options: SelectOption[]
  placeholder: string
  searchPlaceholder: string
  error: string | null
  onRetry: () => void
  /** Hides the label and sizes the trigger to its content, e.g. for a toolbar. */
  compact?: boolean
  /** Disables the control while a change is being saved. */
  disabled?: boolean
}

// cmdk's default filter is fuzzy, which matches too many similar names
const matches = (value: string, search: string) =>
  value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0

export function RemoteSelect({
  id,
  label,
  value,
  onChange,
  options,
  placeholder,
  searchPlaceholder,
  error,
  onRetry,
  compact = false,
  disabled = false,
}: Props) {
  const [open, setOpen] = useState(false)
  const selected = options.find((option) => option.value === value)
  const groups = new Map<string | undefined, SelectOption[]>()
  for (const option of options) {
    const group = groups.get(option.group)
    if (group) group.push(option)
    else groups.set(option.group, [option])
  }

  return (
    <div className={cn('grid min-w-0', compact ? 'gap-1' : 'gap-2')}>
      <Label htmlFor={id} className={cn(compact && 'sr-only')}>
        {label}
      </Label>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            id={id}
            type="button"
            variant={compact ? 'ghost' : 'outline'}
            size={compact ? 'sm' : 'default'}
            role="combobox"
            aria-expanded={open}
            disabled={options.length === 0 || disabled}
            aria-busy={disabled || undefined}
            className={cn(
              'min-w-0 justify-between font-normal',
              compact ? 'text-muted-foreground max-w-64 justify-self-start' : 'border-control w-full',
              !selected && 'text-muted-foreground',
            )}
          >
            <span className="truncate">{selected?.label ?? placeholder}</span>
            <ChevronDown className="text-muted-foreground" />
          </Button>
        </PopoverTrigger>
        <PopoverContent
          align="start"
          className={cn('p-0', compact ? 'w-72' : 'w-(--radix-popover-trigger-width)')}
        >
          <Command filter={matches} defaultValue={value} label={label}>
            <CommandInput placeholder={searchPlaceholder} />
            <CommandList>
              <CommandEmpty>No matches.</CommandEmpty>
              {[...groups].map(([heading, items]) => (
                <CommandGroup key={heading ?? ''} heading={heading}>
                  {items.map((option) => (
                    <CommandItem
                      key={option.value}
                      value={option.value}
                      data-checked={option.value === value}
                      onSelect={() => {
                        onChange(option.value)
                        setOpen(false)
                      }}
                    >
                      <span className="min-w-0 break-all">{option.itemLabel ?? option.label}</span>
                    </CommandItem>
                  ))}
                </CommandGroup>
              ))}
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
      {error && (
        <div className="text-destructive flex items-center justify-between gap-2 text-sm" role="alert">
          <span className="min-w-0 break-words">{error}</span>
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        </div>
      )}
    </div>
  )
}
