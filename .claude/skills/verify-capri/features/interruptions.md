# Interrupted work

When the worker or API stops, as it does when the app updates, a user's task run waits as `Interrupted` and continues by itself in the same run. A chat reply in progress shows that the agent was interrupted, with `Retry`.

## Sub-features

- `interrupt-run` shows a run as `Interrupted` while the worker is stopped, with `Cancel` still offered.
- `interrupt-resume` continues the same run when the worker starts again, and finishes it. After four interruptions the run fails instead.
- `interrupt-chat` saves a reply in progress as interrupted when the API stops.
- `interrupt-chat-retry` sends the interrupted reply's message again.

## How to get to it (user POV)

- Update or restart the app while a task runs or a chat replies, then open the task or chat.

## Driving it with verify.mjs

Preconditions: the [baseline](./README.md#baseline-preconditions). `v restart` stands in for the app stopping the worker or API, migrating and starting it again.

Steps:

- **Start a long run.** Run `v api POST /tasks '{"title":"Slow job","instruction":"Do it [slow]","repos":[],"model":"verify/verify-model"}'`, `v click link "All tasks"`, `v open "Slow job"`, `v wait "Waiting for the model" 90` and `v capture interruptions/running`.
- **Interrupt it.** Restart the worker after 15 seconds, in the background: `(v restart worker 15 > restart.out 2>&1 &)`. Then run `v wait "Interrupted. It continues when the worker starts again" 12`, `v wait "Cancel"`, `v capture interruptions/interrupted` and `v db "SELECT status, interruptions, history IS NOT NULL AS has_history FROM runs"`. The badge, the sidebar's icon and the run say `Interrupted`. The database has `interrupted`, 1 and `has_history` 1.
- **See it continue.** Run `v wait "Stub reply: ok" 60`, `v capture interruptions/resumed`, `v db "SELECT COUNT(*) AS runs, MAX(status) AS status, MAX(history) AS history FROM runs"` and `v db "SELECT id, log LIKE '%\"type\":\"system\"%' AS is_system, log LIKE '%\"type\":\"human\"%' AS is_human, log LIKE '%\"type\":\"interrupted\"%' AS is_interrupted, log LIKE '%\"type\":\"ai\"%' AS is_ai FROM logs ORDER BY id"`. There's still one run, now `success`, with no `history`. Its logs are `system`, `interrupted`, `human` (the note that it continues) and `ai`, and the logs page lists them in that order: the history saved before the interruption isn't logged again, so only the resume note and the reply are new.
- **Interrupt a reply.** Run `v click link "New chat"`, `v fill "Message" "Long one [slow]"`, `v press Enter`, `v wait "Working" 15`, `v restart api`, `v reload`, `v wait "The agent was interrupted before it finished." 20`, `v capture interruptions/chat` and `v db "SELECT role, status, content FROM chat_messages ORDER BY id"`. `Retry` is shown. The reply is saved as `interrupted`, with `The app stopped before this reply finished`.
- **Retry it.** Run `v click button "Retry"`, `v wait "Working" 15`, `v capture interruptions/chat-retry` and `v logs llm`. The last request is `slow` again.

## Gotchas

- `v restart` blocks until the process is back. Run it in the background to see the state in between.
- Cancelling an interrupted run sets it to `cancelling`; it becomes `cancelled` when the worker next starts, not immediately.
- The worker fails a run after its fourth interruption instead of continuing it again.
- The worker cancels the run's context and exits normally on SIGTERM, so `v restart worker` reports `exit 0`.
- The API waits up to 5 seconds for open streams, then cancels them. The reply is saved as interrupted before that.
- A `[slow]` retry takes 2 minutes. Stopping it waits for that too.
