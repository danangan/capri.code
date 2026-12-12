import { useId } from 'react'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'

export type SortDirection = 'asc' | 'desc'

const DEFAULT_FIELDS = [{ value: 'date', label: 'Date' }]

interface Props {
  direction: SortDirection
  onDirectionChange: (direction: SortDirection) => void
  /** Sortable fields. Only Date exists today. */
  fields?: { value: string; label: string }[]
}

/** "Sort by [field] [direction]" controls, shared by every sortable list. */
export function SortControl({ direction, onDirectionChange, fields = DEFAULT_FIELDS }: Props) {
  const fieldId = `sort-field-${useId().replace(/:/g, '')}`

  return (
    <>
      <Label htmlFor={fieldId} className="text-muted-foreground text-xs">
        Sort by
      </Label>
      <NativeSelect id={fieldId} className="h-8 text-sm" defaultValue={fields[0]?.value}>
        {fields.map((field) => (
          <option key={field.value} value={field.value}>
            {field.label}
          </option>
        ))}
      </NativeSelect>
      <NativeSelect
        aria-label="Sort direction"
        className="h-8 text-sm"
        value={direction}
        onChange={(e) => onDirectionChange(e.target.value === 'asc' ? 'asc' : 'desc')}
      >
        <option value="asc">Asc</option>
        <option value="desc">Desc</option>
      </NativeSelect>
    </>
  )
}
