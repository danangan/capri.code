# Retrieval and search

## Today

- `RunStore.GetLogPage` (`backend-go/pkg/tasks/run_store.go:207-232`): `WHERE run_id = ? [AND instr(lower(log), lower(?)) > 0] ORDER BY id [ASC|DESC] LIMIT/OFFSET`.
- `RunStore.SearchLogs` (`run_store.go:236-254`): the same substring match, oldest first.
- `RunStore.GetLatestLog` (`run_store.go:258-266`): `ORDER BY id DESC LIMIT 1`.
- `db.GetPage` always runs a `COUNT(*)` over the matching set before the page query (`backend-go/pkg/db/store.go:77-87`), so every poll pays for a count too.
- API: `GET /runs/{run_id}/logs` and `/logs/latest` (`backend-go/pkg/api/router/tasks.go:190-226`); search is capped at 200 characters.
- UI: logs page polls 10-row pages every 3s (`ui/src/hooks/useRunLogPages.ts:5-6,44-48`), activity tab polls the latest log every 3s (`ui/src/hooks/useLatestRunLog.ts:5`). Polling stops once the run has ended (`useRunLogPages.ts:50-52`).

## Measured (200k rows overall; 20k rows in one run)

| Query | Time |
| --- | --- |
| Page by `run_id`, offset 10000 | 0.31 ms |
| `COUNT(*)` of a 20k-row run | 0.36 ms |
| Latest log | 0.01 ms |
| Substring search, first page, 20k rows | 0.06 ms |
| `COUNT(*)` of substring search, 20k rows | 29.6 ms |
| FTS5 trigram `MATCH` count, 20k rows | 10.1 ms |

Query plans use `logs_run_id` for every per-run read, and `ORDER BY id` adds no sort step because rowid order follows `run_id` inside the index. Retrieval is already fast; the cost is in the search count, and only on long runs.

## Options

| Option | Gain | Cost |
| --- | --- | --- |
| Drop the `COUNT` on poll; count only when rows changed | Saves the 30 ms search count per poll | Small: return `total` only on the first page or when an `after` id appears |
| Keyset pagination (`id > ?`) instead of offset | Constant cost at any depth | Small; UI keeps page numbers by tracking cursors |
| FTS5 `trigram` for substring search | 3x on search count | Index is +34 MB on a 55 MB DB (62%), and it needs triggers or manual sync |
| FTS5 `unicode61` | Much faster, much smaller | Changes semantics: word matching, not substring (existing test searches `SEC` inside `second`) |
| Generated column for `type`/`tool_call_id` + index | Fast filters by type/tool | Doesn't help free-text search |
| Compress rows and decompress on read | Smaller DB | Search must decompress every row; only viable with a separate index |

Recommendation: do the cheap ones first (skip the count on poll, keyset paging). Add FTS5 only if real runs make search slow; trigram is the only one that keeps today's substring semantics.
