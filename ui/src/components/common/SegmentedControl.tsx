import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface Props<T extends string | number> {
  label: string
  options: { value: T; label: string }[]
  value: T | null
  /** Makes it as wide as its container. */
  fill?: boolean
  /** Also called when the selected option is clicked. */
  onChange: (value: T) => void
}

export function SegmentedControl<T extends string | number>({ label, options, value, fill = false, onChange }: Props<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn('bg-muted flex flex-wrap gap-1 rounded-xl p-1', !fill && 'w-fit')}
    >
      {options.map((option) => (
        <Button
          key={option.value}
          type="button"
          size="sm"
          variant="ghost"
          className={cn(
            fill && 'flex-1',
            // Green marks the selection, so magenta stays for primary actions
            option.value === value &&
              'bg-background text-foreground hover:bg-background dark:bg-input dark:hover:bg-input shadow-[inset_0_-2px_0_var(--highlight)]',
          )}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  )
}
