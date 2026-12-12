# Storage volume and retention

## Where the bytes go

- Each row is JSON text: `{"type":..., "content":..., "reasoning":..., "tool_calls":[{"id","name","args"}], "input_tokens", ...}`. Keys repeat in every row, and tool output is stored in full (`backend-go/pkg/agent/log.go:11-36`).
- `runs.history` stores the whole chat history as JSON on the run row, rewritten in full after every agent step (`backend-go/pkg/worker/worker.go:207`, `backend-go/pkg/tasks/run_store.go:131-135`). That duplicates what the logs already hold, and the total bytes written over a run grow quadratically with its length.
- No retention: logs are deleted only with the task or run (`backend-go/pkg/tasks/task_store.go:278-295`, `run_store.go:151-159`). The cleanup worker handles sandbox VMs and folders, not logs.
- SQLite overhead: 4 KB pages, free pages after deletes, and a rollback journal (no WAL today). SQLCipher encrypts each page in place, so data doesn't compress after the fact.

## Measured

- 20k log rows -> 18.6 MB, about 931 bytes/row.
- 200k rows -> 214 MB.
- zstd on log text: per row ~333 B vs 895 B raw (37%); per run 15% of raw; per-run gzip 12% (synthetic, repetitive text; real tool output is less compressible, expect 2-4x).
- Real DBs on this machine: `~/.capri/data/capri-go.db` 1.3 MB, `~/.capri-dev/data/capri-go.db` 10 MB (both SQLCipher, so not inspectable).

## Options

| Option | Saving | Effect on search | Complexity |
| --- | --- | --- | --- |
| Stop rewriting full history every step (append-only or write on interrupt only) | Largest IO/space win; history duplicates logs | None | Small-medium |
| zstd each log row before insert, store BLOB | ~2.5-3x on rows | Search needs decompression of every candidate row | Small |
| zstd per-run segments (one blob per N logs) | ~5-7x | Search only inside a segment after an index hit | Medium |
| Truncate large tool outputs (keep head/tail) | Bounded per-row size | Search misses the elided middle | Small, lossy |
| Retention: delete logs of finished runs after N days | Bounded DB growth | None | Small (cleanup worker) |
| `VACUUM`/`auto_vacuum=INCREMENTAL` after deletes | Reclaims free pages | None | Small |
| Move logs out of the encrypted DB | SQLCipher overhead only (~1-2%) | Depends on the store | Large |

Recommendation: fix the history rewrite first, then add retention, then compress rows if size still matters. Compression and substring search pull in opposite directions, so pair compression with an index (see `retrieval-search.md`).
