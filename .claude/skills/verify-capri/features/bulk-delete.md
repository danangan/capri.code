# Bulk delete

A user can select several chats or tasks in the history, on one page or all of them, and delete them together. Tasks that are running, cancelling or interrupted, and chats with a reply that is running, are kept.

## Sub-features

- `bulk-select` selects items one at a time, including on different pages, without opening them. In a wide window, a row's checkbox shows on hover or focus, and every row's shows while anything is selected.
- `bulk-select-page` selects everything on the page.
- `bulk-select-all` selects every result, on all pages.
- `bulk-clear` clears the selection.
- `bulk-filter` clears the selection when the search or filters change.
- `bulk-cancel` deletes nothing if it isn't confirmed.
- `bulk-delete` deletes only what's selected.
- `bulk-wait` disables the checkboxes and buttons while it's selecting every result, but the search and filters stay usable and clear the selection if changed.
- `bulk-failed` only keeps what wasn't deleted selected if a delete fails.
- `bulk-running` keeps tasks that are running, cancelling or interrupted, and chats whose reply is running, and says so.

## How to get to it (user POV)

- Choose `Chats` or `Tasks` in the sidebar, then use the checkboxes.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Tasks are created with the app's API, because they have a repository. A task `POST` returns 202.

Steps:

- **Set up the tasks.** Run `for i in 1 2 3 4 5 6 7 8 9 10 11 12; do v api POST /tasks "{\"title\":\"Report $i\",\"instruction\":\"Make a report\",\"repos\":[\"verify/reports\"],\"schedule\":\"0 9 * * 1\",\"model\":\"verify/verify-model\"}"; done` and `v api POST /tasks '{"title":"Keep me","instruction":"Something else","repos":["verify/keep"],"schedule":"0 9 * * 1","model":"verify/verify-model"}'`. There are 13 scheduled tasks, which don't run.
- **Select two, on different pages.** Run `v click link "All tasks"`, `v wait "Page 1 of 2"`, `v capture bulk-delete/checkboxes-hidden` (no row checkboxes until hover), `v click checkbox "Select Report 12"`, `v wait "1 selected"`, `v click button "Next"`, `v wait "Page 2 of 2"`, `v click checkbox "Select Report 1"`, `v wait "2 selected"` and `v capture bulk-delete/two`. The history stays open, and the first one is still selected.
- **Cancel.** Run `v click button "Delete 2 tasks"`, `v wait "Delete 2 tasks?"`, `v capture bulk-delete/confirm`, `v click button "Cancel"`, `v wait "2 selected"` and `v db "SELECT COUNT(*) AS tasks FROM tasks"`. There are still 13.
- **Delete them.** Run `v click button "Delete 2 tasks"`, `v wait "Delete 2 tasks?"`, `v click button "Delete"`, `v gone "2 selected"` and `v db "SELECT COUNT(*) AS tasks, SUM(title IN ('Report 1', 'Report 12')) AS deleted_ones FROM tasks"`. There are 11, and `deleted_ones` is 0.
- **Clear the selection by filtering.** Run `v click checkbox "Select all on this page"`, `v wait "selected"`, `v fill "Search tasks" "report"`, `v gone "selected"`, `v wait "verify/reports"` and `v capture bulk-delete/filtered`. Nothing is selected.
- **Select a page, then everything.** Keep the search, then add two more reports so that there are two pages of them. Run `for i in 13 14; do v api POST /tasks "{\"title\":\"Report $i\",\"instruction\":\"Make a report\",\"repos\":[\"verify/reports\"],\"schedule\":\"0 9 * * 1\",\"model\":\"verify/verify-model\"}"; done`, `v wait "Page 1 of 2" 15`, `v click checkbox "Select all on this page"`, `v wait "10 selected"`, `v capture bulk-delete/page`, `v click button "Select all 12"`, `v wait "12 selected"` and `v capture bulk-delete/all`. First the 10 on the page are selected, then all 12 results.
- **Clear them, then select them again.** Run `v click button "Clear"`, `v gone "selected"`, `v capture bulk-delete/clear`, `v click checkbox "Select all on this page"`, `v click button "Select all 12"` and `v wait "12 selected"`. Nothing was selected after `Clear`.
- **Add one after selecting.** It also matches the search. Run `v api POST /tasks '{"title":"Late report","instruction":"Make a report","repos":["verify/late"],"schedule":"0 9 * * 1","model":"verify/verify-model"}'`, `v wait "verify/late" 15`, `v wait "12 selected"`, `v click button "Delete 12 tasks"`, `v wait "Delete 12 tasks?"`, `v click button "Delete"`, `v gone "12 selected"`, `v capture bulk-delete/deleted` and `v db "SELECT title FROM tasks ORDER BY title"`. Only `Keep me`, which didn't match, and `Late report`, which wasn't selected, are left.
- **Keep a running task.** Run `v api POST /tasks '{"title":"Busy","instruction":"Busy [slow]","repos":["verify/busy"],"model":"verify/verify-model"}'`, `v fill "Search tasks" ""`, `v wait "verify/busy" 15`, `v open "Busy"`, `v wait "In progress" 90`, `v click link "All tasks"`, `v wait "verify/busy"`, `v click checkbox "Select all on this page"`, `v wait "3 selected"`, `v click button "Delete 3 tasks"`, `v wait "Delete 3 tasks?"`, `v click button "Delete"`, `v wait "1 task is running"`, `v wait "1 selected"`, `v capture bulk-delete/running` and `v db "SELECT t.title, r.status FROM tasks t LEFT JOIN runs r ON r.task_id = t.id"`. Only `Busy` is left. It's still running and still selected.
- **Clear the warning.** Run `v api POST /tasks '{"title":"Idle","instruction":"Idle","repos":["verify/idle"],"schedule":"0 9 * * 1","model":"verify/verify-model"}'`, `v wait "verify/idle" 15`, `v click button "Clear"`, `v click checkbox "Select Idle"`, `v wait "1 selected"`, `v gone "1 task is running"` and `v capture bulk-delete/cleared-warning`. The warning doesn't come back.
- **Delete more than one batch, when the second fails.** Run `for i in $(seq 103); do v api POST /tasks "{\"title\":\"Batch $i\",\"instruction\":\"Batch\",\"repos\":[\"verify/batch\"],\"schedule\":\"0 9 * * 1\",\"model\":\"verify/verify-model\"}" > /dev/null; done`, `v fill "Search tasks" "Batch"`, `v gone "verify/busy"`, `v wait "Page 1 of 11" 15`, `v click checkbox "Select all on this page"`, `v delay GET "/tasks?limit=100" 3`, `v click button "Select all 103"`, `v wait "Selecting…"`, `v snapshot`, `v capture bulk-delete/selecting`, `v wait "103 selected" 15`, `v click button "Delete 103 tasks"`, `v wait "Delete 103 tasks?"`, `v delay POST /tasks/bulk-delete 1`, `v fail POST /tasks/bulk-delete`, `v click button "Delete"`, `v wait "Stub API failure" 15`, `v capture bulk-delete/failed`, `v click button "Cancel"`, `v gone "103 selected"`, `v wait "3 selected"`, `v db "SELECT COUNT(*) AS batch FROM tasks WHERE title LIKE 'Batch %'"`, `v click button "Delete 3 tasks"`, `v wait "Delete 3 tasks?"`, `v click button "Delete"`, `v wait "No matches."` and `v db "SELECT title FROM tasks ORDER BY title"`. While it's selecting, `Clear` and every checkbox are disabled. The first 100 are deleted, so only 3 are still selected. Then those are deleted too, and only `Busy` and `Idle` are left.
- **Delete chats.** Run `for i in 1 2 3; do v api POST /chats "{\"message\":\"Chat number $i\",\"model\":\"verify/verify-model\"}"; done`, `v click link "All chats"`, `v open "Chat number 3"`, `v wait "Stub reply: ok" 30`, `v click link "All chats"`, `v click checkbox "Select Chat number 1"`, `v click checkbox "Select Chat number 2"`, `v click button "Delete 2 chats"`, `v wait "Delete 2 chats?"`, `v click button "Delete"`, `v gone "2 selected"`, `v capture bulk-delete/chats` and `v db "SELECT (SELECT GROUP_CONCAT(title) FROM chats) AS chats, (SELECT COUNT(*) FROM chat_messages) AS messages"`. Only `Chat number 3` and its two messages are left, and the sidebar only lists that chat.
- **Use a small window.** Run `v resize 480 600`, `v click checkbox "Select all on this page"`, `v wait "1 selected"` and `v capture bulk-delete/small`. Nothing is wider than the window.

## Gotchas

- Choosing `Tasks` or `Chats` while it's already open keeps the search and filters.
- The button that opens the confirmation has the number in its name, such as `Delete 2 tasks`. The one that confirms it is `Delete`.
- Use `Select <title>` for the checkboxes. If there's no title, it's the instruction.
- New items show up within 5 seconds, when the list refreshes.
- The stub's `[slow]` reply takes 2 minutes. Finish that step before then.
- `test_bulk_delete.py` covers a running task in the API. A chat is never kept: deleting it stops a reply in progress. Failing to select every result isn't covered.
- An interrupted task is kept like a running one.
