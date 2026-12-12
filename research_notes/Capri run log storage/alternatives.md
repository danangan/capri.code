# Simpler designs

What the product needs: per-run ordered logs, the latest log for the activity tab, paged reads, case-insensitive substring search, deletion with the run/task, crash safety, and encryption at rest. Everything else is optional.

## Current design

One JSON row per log in SQLite, `logs_run_id` index, `instr(lower(...))` search, full-history rewrite on the `runs` row. The code is already small: `AddLog`, `GetLogPage`, `SearchLogs`, `GetLatestLog`, `toLog` (`backend-go/pkg/tasks/run_store.go:179-277`).

## Candidates

| Design | Speed | Search | Space | Simplicity |
| --- | --- | --- | --- | --- |
| SQLite + WAL + batched writes (keep design) | Large write win | Unchanged | Unchanged | Lowest: 2 pragmas + one transaction |
| SQLite + FTS5 trigram | Read win | Same semantics, faster | +60% | Medium: triggers or manual sync |
| SQLite + compressed rows + FTS index | Read/write similar | Faster via index | ~3x smaller | Medium-high |
| Append-only JSONL per run + small SQLite index | Fast appends, sequential | Needs an index or a scan | Depends on compression | Medium: file lifecycle, deletion, encryption |
| One blob per run/segment, streamed | Fast bulk | Poor unless segmented | Good with zstd | Medium: paging inside a blob |
| Embedded log library (e.g. an event log package) | Varies | Varies | Varies | Adds a dependency and its model |

## What is genuinely simpler

- Keeping SQLite and only adding `journal_mode=WAL`/`synchronous=NORMAL` plus one transaction per step: no schema change, no new code paths, and it removes the biggest cost.
- Stopping the full-history rewrite removes code (a per-step write of the whole history) rather than adding it.
- FTS5 with external content is more code (triggers), not less; it's only worth it if search gets slow.
- A JSONL file per run moves work out of SQLite but adds file lifecycle, encryption, and deletion code. It is only simpler if the log volume becomes large enough that SQLite's page overhead matters, which today's 1-10 MB DBs say it doesn't yet.

Recommendation: keep the SQLite design. The simpler implementation is the current one with better pragmas, batched writes, no history duplication, and retention, not a different store.
