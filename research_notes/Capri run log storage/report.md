# Capri run log storage

How to make the run logs in the `logs` table faster to write, read and search, smaller, and simpler to maintain. Process logs under `~/.capri/logs` are out of scope. Evidence and measurements are in the four notes next to this file.

## What it does today

- One JSON text row per log: `logs (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, log TEXT NOT NULL)` plus `logs_run_id` (`backend-go/pkg/db/schema.go:80-84`).
- Each log is a separate autocommit `INSERT` (`backend-go/pkg/tasks/run_store.go:179-186`), with no batching.
- The DB runs with SQLite defaults: `journal_mode=DELETE`, `synchronous=FULL`, one connection per process, 30s busy timeout, SQLCipher encryption (`backend-go/pkg/db/engine.go:93-104`).
- Reads page by `run_id` ordered by `id`; search is `instr(lower(log), lower(?))` (`run_store.go:207-254`). Every page request also runs a `COUNT` (`backend-go/pkg/db/store.go:77-87`).
- The UI polls a 10-row page, and the latest log, every 3 seconds while a run is unfinished (`ui/src/hooks/useRunLogPages.ts`, `useLatestRunLog.ts`).
- The full chat history is rewritten onto `runs.history` after every agent step (`backend-go/pkg/worker/worker.go:207`, `run_store.go:131-135`), duplicating log content.
- Nothing expires: logs go only when the task or run is deleted.

## Findings, by weight

1. **Writes are fsync-bound.** Measured single-row inserts: 0.41 ms today, 0.03 ms with WAL + `synchronous=NORMAL`, 0.01 ms batched. That is a 13-40x difference for two pragmas and one transaction.
2. **History rewrites dominate IO.** Every step writes the entire history again, so bytes written grow quadratically with run length, and the content is already in the logs.
3. **Retrieval is already fast.** Page, count and latest-log reads are under 0.5 ms even with 20k rows in one run. Only the search `COUNT` is slow (30 ms at 20k rows), and the UI pays it every 3 seconds.
4. **Search is a full scan of the run's text.** FTS5 trigram makes it 3x faster but adds 62% to the DB size; `unicode61` is cheaper but changes substring semantics.
5. **No retention.** The DB only grows, and every later read and search pays for old runs.
6. **Compression works.** Per-run zstd is 15% of raw on repetitive text, per-row 37%; real tool output will land in between (2-4x). SQLCipher encrypts pages, so compression has to happen before the insert.

## Recommended order

| Step | Change | Why | Effort |
| --- | --- | --- | --- |
| 1 | `PRAGMA journal_mode=WAL` and `synchronous=NORMAL` on connect | 13x faster writes, readers stop blocking the writer | One line in `engine.go` |
| 2 | Wrap a step's logs (and usage) in one transaction, or a small write-behind queue flushed per step | 40x fewer fsyncs | Small |
| 3 | Stop rewriting the full history every step: append, or save only when interrupted | Biggest IO and space win, deletes code | Small-medium |
| 4 | Skip the `COUNT` on poll (count only when new rows appeared), use keyset paging | Removes the 30 ms search count from every poll | Small |
| 5 | Retention: delete logs of finished runs after N days in the cleanup worker | Bounds DB growth | Small |
| 6 | Compress rows (zstd BLOB) if size still matters, paired with an index for search | 2-4x smaller | Medium |
| 7 | FTS5 trigram only if real runs make search slow | 3x search, +60% size | Medium |

## What stays simple

Keep SQLite. Steps 1-5 add almost no code and remove some (the per-step history write). Moving logs to JSONL files or a blob-per-run would add file lifecycle, encryption and deletion code without a size problem to justify it yet: the real DBs on this machine are 1.3 MB and 10 MB.

## Caveats

- Measurements used plain SQLite with the same schema. SQLCipher adds per-page encryption cost, so the absolute numbers are higher in the app, but the relative gains (WAL, batching) hold.
- The app's live DB is SQLCipher-encrypted, so the split between log rows and other tables in real data could not be measured; the per-row sizes above come from synthetic logs shaped like `ToLog`'s output.
- No product code was changed; this is read-only research.
