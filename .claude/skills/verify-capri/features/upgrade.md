# Upgrade a database

After an app update, a user keeps the chats, tasks, runs, logs and schedules from the older version, and gets a backup of the old database.

## Sub-features

- `upgrade-history` keeps finished runs, results and logs.
- `upgrade-status` keeps the status of tasks that never ran or are waiting for a schedule.
- `upgrade-interrupted` continues a run that was running, from the start, in the same run.
- `upgrade-queue` runs a task that was already in the queue.
- `upgrade-chat` keeps chats, which can still be continued.
- `upgrade-prompt` keeps tasks' system prompts.
- `upgrade-backup` saves the database from before the upgrade.

## How to get to it (user POV)

- Open the updated app. It upgrades the database as it starts.

## Driving it with verify.mjs

Preconditions:

- A new run started with `up --old-database 0001_baseline` instead of `up`. It uses [made-up data](../fixtures/) at that revision, in a plaintext database like older versions made. The upgrade also encrypts it, and the backup has the same key. Otherwise, follow the [baseline](./README.md#baseline-preconditions).

Steps:

- **Check the upgrade and backup.** Run `v db "SELECT version_num FROM alembic_version"`, `v db "SELECT version_num FROM alembic_version" backup`, `v db "SELECT id FROM tasks ORDER BY id" backup` and `v db "SELECT COUNT(*) AS without_title FROM tasks WHERE title IS NULL"` and `v db "SELECT SUM(disabled) AS disabled FROM tasks"`. The database is at the newest migration in `core/db/migrations/versions`, and the backup is at `0001_baseline`. Both have all five tasks, none with a title, and none is disabled.
- **See old results.** Open the finished task from the history. Run `v click link "Tasks"`, `v open "Old finished job"`, `v wait "Second attempt worked"`, `v wait "First attempt broke"` and `v capture upgrade/history`. Both runs are listed, newest first, with the result and the error already shown.
- **See old logs.** Check which run has the log. Run `v db "SELECT run_id, json_extract(log, '$.content') AS content FROM logs WHERE run_id IN ('old-run-1', 'old-run-2') ORDER BY run_id"` and `v api GET /runs/old-run-2/logs`. Each run still has its own log.
- **See a task that never ran.** Open it. Run `v click link "Tasks"`, `v open "Old unstarted job"`, `v wait "Cancelled"`, `v wait "No runs match"` and `v capture upgrade/never-ran`. It's still cancelled, with no runs.
- **See a schedule.** Open the scheduled task. Run `v click link "Tasks"`, `v open "Old monthly job"`, `v wait "Next run"`, `v wait "No runs match"`, `v capture upgrade/schedule` and `v db "SELECT next_run_at FROM tasks WHERE id = 'old-scheduled'"`. The next run is still in January 2099, in UTC.
- **See interrupted work.** Open the task that was running. Run `v click link "Tasks"`, `v open "Old interrupted job"`, `v wait "Stub reply: ok" 90`, `v capture upgrade/interrupted` and `v db "SELECT status, interruptions FROM runs WHERE id = 'old-run-3'"`. Its run continued and succeeded, with 1 interruption. It had no saved messages, so its logs show the system prompt and task again after `interrupted`.
- **Check the system prompt.** Run `v db "SELECT id, system_prompt FROM tasks WHERE system_prompt IS NOT NULL"`. `old-cancelled` still has `Old system prompt`.
- **See queued work.** Open the task that was in the queue. Run `v click link "Tasks"`, `v open "Old queued job"`, `v wait "Stub reply: calculator returned 42" 90` and `v capture upgrade/queued`. It ran successfully.
- **See an old chat.** Open the chat from the history. Run `v click link "Chats"`, `v open "Old chat"`, `v wait "Old answer"`, `v capture upgrade/chat`, `v fill "Message" "Follow up"`, `v press Enter`, `v wait "Stub reply: ok" 60`, `v capture upgrade/chat-followup` and `v db "SELECT COUNT(*) AS messages FROM chat_messages WHERE chat_id = 'old-chat'"`. Both messages are shown, and the chat still replies. `messages` is 4.

## Gotchas

- The made-up data has no run that was being cancelled, which would become cancelled, and no unfinished chat reply. Report those as not verified.
- Don't replace the made-up data with a copy of the user's database, or update the schemas. When a migration is added, keep this fixture and add one for the revision being replaced, with its name in `OLD_DATABASES` in `verify.mjs`.
- `v up` saves the stub LLM server's settings after the upgrade, so this doesn't prove that saved settings and secrets are kept.
- Databases from before Alembic are refused, not upgraded. `test_upgrade.py` covers that, failed upgrades, simultaneous upgrades and the API refusing to start until `main db migrate` has run.
- Going back to an older version with the backup isn't covered.
- This uses the Python backend and its `capri.db`. The Go backend has its own `capri-go.db` and no Alembic revisions; it doesn't upgrade this database.
- Deleting the VM of `old-run-3` isn't covered, since it never had one.
