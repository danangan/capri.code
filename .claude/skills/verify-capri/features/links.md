# Links to a task, a run or a chat

A `capri://` link opens the task, the run or the chat it names, whether Capri is closed or already open. A link to something that no longer exists opens its page, and the page says it's gone.

## Sub-features

- `link-task` opens a task's page from `capri://task/{id}`, in a closed app or one that's already running, without starting a second copy.
- `link-chat` opens a chat's page from `capri://chat/{id}`, at `#/chats/{chat}`, in a closed app or one that's already running. A link to a chat that doesn't exist opens its page, which shows `Chat not found`.
- `link-run` opens a run's own page from `capri://run/{id}`, at `#/runs/{run}`, which is the run's page with no task in the link. The page reads the task from the run, so `Back to task` and the sidebar still point at it.
- `link-missing` opens the page of a task, run or chat that doesn't exist, such as a deleted one, and shows `Task not found`, `Run not found` or `Chat not found` rather than a blank window or a crash.
- `link-malformed` shows the same `Capri can't open that link` dialog for a link whose percent-escape is broken, such as `capri://task/%E0%A4%A`, `capri://task/task%` or `capri://run/%`, rather than throwing and leaving the window blank. A hash with one, such as `#/tasks/%E0%A4%A`, opens a new task, as an unmatched hash does.
- `link-unknown` says `Capri can't open that link` for a link the app has no page for, such as `capri://settings`, rather than opening nothing.
- `link-run-route` keeps the run's page after a reload of `#/runs/{run}`, as a link's page has to survive one.

## How to get to it (user POV)

- Open a `capri://task/{id}`, `capri://run/{id}` or `capri://chat/{id}` link, from a note, a terminal, or another app.
- The task and run IDs are on the task page's `Task options` and on the run's page, as `Run ID`. The chat ID is in the address bar of the chat's page, at `#/chats/{chat}`.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- The Tauri shell is replaced here, so the links themselves can't be opened. The pages they open are checked, and the shell's part is reported as unverified.

Steps:

- **Set up a successful task.** Run `v api POST /tasks '{"instruction":"Link job [calc]","repos":["verify/example"],"model":"verify/verify-model"}'`, `v click link "All tasks"`, `v open "Link job [calc]"` and `v wait "Stub reply: calculator returned 42" 90`. The status is 202, and the run succeeds.
- **Open a task's page by its ID.** Run `v db "SELECT id FROM tasks"` and `v goto "#/tasks/<the id>"`, `v wait "Link job [calc]"` and `v capture links/task`. The task's page opens, the same as from the history.
- **Open a run's page by its ID alone.** Run `v db "SELECT id FROM runs"`, `v goto "#/runs/<the run id>"`, `v wait "Run ID"`, `v wait "Stub reply: calculator returned 42"` and `v capture links/run`. The run's page opens without a task in the link, with its result, and `Back to task` goes to `Link job [calc]`.
- **Reload it.** Run `v reload`, `v wait "Run ID"` and `v capture links/run-reloaded`. The same run's page opens again, not the task's page or the list.
- **Open a task that doesn't exist.** Run `v goto "#/tasks/no-such-task"`, `v wait "Task not found"` and `v capture links/task-missing`. The page shows the API's `Task not found`, with the sidebar and the menu still working.
- **Open a run that doesn't exist.** Run `v goto "#/runs/no-such-run"`, `v wait "Run not found"` and `v capture links/run-missing`. The page shows `Run not found` rather than an empty page or an error the user can't read.
- **Open a chat by its ID.** Run `v api POST /chats '{"message":"Link chat [calc]","model":"verify/verify-model"}'`, `v db "SELECT id FROM chats"`, `v goto "#/chats/<the chat id>"` and `v capture links/chat`. The chat's page opens with the reply, the same as from the history.
- **Open a chat that doesn't exist.** Run `v goto "#/chats/no-such-chat"`, `v wait "Chat not found"` and `v capture links/chat-missing`. The page shows the API's `Chat not found` rather than an empty page or an error the user can't read.
- **Go somewhere else.** Run `v click link "All tasks"` and `v wait "Link job [calc]"`. The history opens, so a missing link's page doesn't trap the app.

## Gotchas

- **The links are unverified.** `v` runs the UI in a browser with a shim in place of the Tauri shell ([tauri-shim.js](../scripts/tauri-shim.js)), so `capri://` links, the scheme's registration, `getCurrent` for the link the app was started with, `onOpenUrl` for one that arrives while it runs, taking focus, and the dialogs of `link-unknown` and `link-malformed` are all out of reach. Report them as unverified, as [SKILL.md](../SKILL.md#evidence) says. `link-unknown` and `link-malformed` are covered by `DeepLink.test.tsx` and `deepLink.test.ts`, and the rest of the app by the steps above. A malformed hash is reachable in the browser, at `v goto "#/tasks/%E0%A4%A"`, which shows the new-task page.
- macOS only registers the scheme for a built app, so a source build's links open an installed Capri instead. Check this with a packaged build.
- A link opens a page, not a check that the id exists: `link-missing` passes because the page reports the API's 404, not because the app looked the id up first.
