# Write path

Scope: the run logs in the `logs` table (not `~/.capri/logs/*.log`, which are process logs).

## Today

Each log is one JSON text row in `logs`:

- Schema: `logs (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, log TEXT NOT NULL)` with `logs_run_id` on `run_id` (`backend-go/pkg/db/schema.go:80-84`, recreated in migration `0002_log_ids` at `schema.go:110-117`).
- Path: agent message -> `ToLog` (`backend-go/pkg/agent/log.go:11-36`) -> `MessageLogger.NewLogs` (`log.go:71-83`) -> `TaskAgent.Start`'s `collect`/`onLog` (`backend-go/pkg/agent/task.go:143-175`) -> worker `addLog` (`backend-go/pkg/worker/worker.go:453`) -> `TaskService.AddLog` (`backend-go/pkg/tasks/service.go:295`) -> `RunStore.AddLog` (`backend-go/pkg/tasks/run_store.go:179-186`).
- `AddLog` redacts secrets (`security.RedactLog`), adds `created_at`, marshals, and does one `INSERT`.
- Each insert is its own autocommit statement: no batching, no transaction around a step's logs.
- Engine: SQLCipher via `go-sqlcipher`, one connection per process, `_busy_timeout=30000`, and no `journal_mode` or `synchronous` pragma (`backend-go/pkg/db/engine.go:93-104`). So SQLite defaults apply: `journal_mode=DELETE`, `synchronous=FULL`.
- API and worker are separate processes writing the same file, so a writer waits up to 30s for the other one.

## Measured (plain SQLite, same schema; SQLCipher adds per-page encryption on top)

300 single-row autocommit inserts:

| Setting | ms/insert |
| --- | --- |
| DELETE journal, FULL, autocommit (today's defaults) | 0.41 |
| DELETE journal, NORMAL, autocommit | 0.27 |
| WAL, FULL, autocommit | 0.09 |
| WAL, NORMAL, autocommit | 0.03 |
| WAL, NORMAL, batched in one transaction | 0.01 |

Switching to WAL is ~13x; batching a step's logs is ~40x. The rollback journal and the fsync per insert dominate.

## Speedups, by cost

1. `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL` once on connect. ~13x, one line, keeps crash safety for a local app (a crash can lose the last commits, not corrupt the DB). Readers stop blocking the writer.
2. Wrap the logs produced by one agent step in one transaction (or a small write-behind queue flushed per step). Removes most fsyncs.
3. Keep the insert statement prepared; GORM already reuses it per connection, so this is minor compared to 1 and 2.

## Contention

Two processes on one DB with a single connection each means log writes can block on `runs`/`tasks` writes and vice versa. WAL removes reader/writer blocking; batched writes shorten write holds.
