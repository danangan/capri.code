import { useCallback, useState, type ReactNode } from 'react'
import { listAllIds, MAX_BATCH, type BulkDeleteResult, type Filters, type Page } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Pagination } from '@/components/common/Pagination'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Skeleton } from '@/components/ui/skeleton'
import { useAction } from '@/hooks/useAction'
import { detailHref, newHref, type Section } from '@/hooks/useHashRoute'
import { usePages } from '@/hooks/usePages'
import { cn } from '@/lib/utils'
import { BulkActions } from './BulkActions'

const POLL_MS = 5000

export interface ResultsProps<T> {
  section: Section
  title: string
  emptyText: string
  /** Must not change on each render. */
  fetchPage: (limit: number, offset: number, filters: Filters) => Promise<Page<T>>
  renderItem: (item: T) => ReactNode
  getName: (item: T) => string
  /** For up to MAX_BATCH IDs. */
  deleteItems: (ids: string[]) => Promise<BulkDeleteResult>
  /** What else deleting them does. */
  deleteDescription: string
  onDeleted: () => void
}

/** Use the filters as the key. When they change, it starts from the first page and
 * clears the selection, so that items that are no longer shown can't be deleted. */
export function HistoryResults<T extends { id: string }>({
  section,
  title,
  emptyText,
  fetchPage,
  renderItem,
  getName,
  deleteItems,
  deleteDescription,
  onDeleted,
  filters,
}: ResultsProps<T> & { filters: Filters }) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const fetchMatches = useCallback(
    (limit: number, offset: number) => fetchPage(limit, offset, filters),
    [fetchPage, filters],
  )
  const { items, total, error, page, pages, setPage, refresh } = usePages(fetchMatches, POLL_MS)

  const selectAll = useAction()

  function select(ids: string[], checked: boolean) {
    setSelected((current) => {
      const next = new Set(current)
      ids.forEach((id) => (checked ? next.add(id) : next.delete(id)))
      return next
    })
  }

  async function deleteSelected() {
    try {
      const ids = [...selected]
      let keptCount = 0
      for (let i = 0; i < ids.length; i += MAX_BATCH) {
        const batch = ids.slice(i, i + MAX_BATCH)
        const { kept } = await deleteItems(batch)
        // Right away, since the next batch could fail
        select(
          batch.filter((id) => !kept.includes(id)),
          false,
        )
        keptCount += kept.length
      }
      return keptCount
    } finally {
      // Some may have been deleted even if it failed
      await refresh()
      onDeleted()
    }
  }

  return (
    <>
      {error && <ErrorAlert>{error}</ErrorAlert>}
      {!items && !error && [0, 1, 2].map((i) => <Skeleton key={i} className="h-20" />)}
      {items?.length === 0 &&
        (Object.values(filters).some(Boolean) ? (
          <p className="text-muted-foreground text-sm" role="status">
            No matches.
          </p>
        ) : (
          <div className="grid justify-items-start gap-3 py-6" role="status">
            <p className="text-muted-foreground text-sm">{emptyText}</p>
            <Button asChild size="sm">
              <a href={newHref(section)}>
                <Plus /> {section === 'chat' ? 'New chat' : 'New task'}
              </a>
            </Button>
          </div>
        ))}
      {((items && items.length > 0) || selected.size > 0) && (
        <BulkActions
          section={section}
          pageIds={items?.map((item) => item.id) ?? []}
          selected={selected}
          total={total}
          description={deleteDescription}
          onSelect={select}
          selectAll={{
            ...selectAll,
            run: () =>
              selectAll.run(async () => setSelected(new Set(await listAllIds(fetchMatches)))),
          }}
          onClear={() => setSelected(new Set())}
          onDelete={deleteSelected}
        />
      )}
      {items && items.length > 0 && (
        <ul className="grid gap-3" aria-label={title}>
          {items.map((item) => (
            <li key={item.id} className="group flex min-w-0 items-center gap-1">
              {/* Not in the link, so that it doesn't open it. Shown on hover or focus once the
                  pointer can hover, and always while something is selected. */}
              <label
                className={cn(
                  'cursor-pointer p-2 focus-within:opacity-100 md:group-hover:opacity-100',
                  selected.size === 0 && 'md:opacity-0',
                )}
              >
                <Checkbox
                  aria-label={`Select ${getName(item)}`}
                  checked={selected.has(item.id)}
                  disabled={selectAll.pending}
                  onChange={(e) => select([item.id], e.target.checked)}
                />
              </label>
              <a
                href={detailHref(section, item.id)}
                className="bg-card hover:bg-muted flex min-w-0 flex-1 flex-col gap-1 rounded-xl px-4 py-3 transition-colors"
              >
                {renderItem(item)}
              </a>
            </li>
          ))}
        </ul>
      )}
      <Pagination label={`${title} pages`} page={page} pages={pages} onChange={setPage} />
    </>
  )
}
