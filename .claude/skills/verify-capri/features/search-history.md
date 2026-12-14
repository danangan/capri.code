# Search the history

A user can find any chat or task by searching and filtering its history, not only the ones on the current page. Tasks can have a title, which is shown instead of the repository or instruction; without one, the instruction's first line is shortened to 60 characters, or shown as `Untitled task` when empty.

## Sub-features

- `search-task-title` shows a task's title in the history, sidebar and task page. Without one, they show the instruction's first line, shortened to 60 characters, or `Untitled task`.
- `search-tasks` searches titles, instructions and repositories.
- `search-task-times` shows, under each task, when its last run started, or when it was created if it hasn't run, and a schedule's next run.
- `history-new` has `Create task` or `Start chat` in the history's header, which opens the new task or chat page, with or without results.
- `search-task-filters` filters tasks by type and status, along with the search.
- `search-chats` searches chats' titles and repositories.
- `search-chat-filter` filters chats by whether they have a repository.
- `search-pages` finds results from other pages, and starts from their first page.
- `search-empty` says when nothing matches.

## How to get to it (user POV)

- Choose `Chats` or `Tasks` in the sidebar.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Tasks and chats with a repository are created with the app's API, because [choosing one in the form uses a stubbed list](./create-task.md). A task `POST` returns 202. A chat `POST` streams its first reply and returns 200.

Steps:

- **Set up a finished task with a title.** Run `v api POST /tasks '{"title":"Login page","instruction":"Add things up [calc]","repos":["verify/web"],"model":"verify/verify-model"}'`, `v click link "All tasks"`, `v open "Login page"`, `v wait "Stub reply: calculator returned 42" 90` and `v capture search-history/title`. The page's heading is the title, and `verify/web` is under `Repository`.
- **Set up scheduled tasks.** They fill more than one page. Run `for i in 1 2 3 4 5 6 7 8 9 10 11; do v api POST /tasks '{"instruction":"Weekly report","repos":["verify/reports"],"schedule":"0 9 * * 1","timezone":"UTC","model":"verify/verify-model"}'; done`, `v click link "All tasks"`, `v wait "Page 1 of 2"`, `v gone "verify/web"`, `v wait "Next run in"` and `v capture search-history/first-page`. Each scheduled task shows its next run; none has run yet. On the second page, `Login page` shows `Last run`. `Login page` is on the second page.
- **Search the titles.** Search for the title in capitals, from the second page. Run `v click button "Next"`, `v wait "Page 2 of 2"`, `v fill "Search tasks" "LOGIN"`, `v gone "verify/reports"`, `v wait "verify/web"` and `v capture search-history/by-title`. It's the only result.
- **Search the instructions and repositories.** Run `v fill "Search tasks" "verify/rep"`, `v wait "Page 1 of 2"`, `v gone "verify/web"`, `v capture search-history/by-repository`, `v fill "Search tasks" "add things"`, `v gone "verify/reports"`, `v wait "verify/web"` and `v capture search-history/by-instruction`. The first search finds the 11 reports, and starts from their first page. The second finds `Login page`.
- **Filter by type.** Clear the search, then choose a type. Run `v fill "Search tasks" ""`, `v wait "Page 1 of 2"`, `v select "Type" "One-time"`, `v gone "verify/reports"`, `v wait "verify/web"`, `v capture search-history/one-time`, `v select "Type" "Scheduled"`, `v wait "Page 1 of 2"`, `v gone "verify/web"` and `v capture search-history/scheduled`. `One-time` only shows `Login page`, and `Scheduled` only shows the reports.
- **Combine everything.** Run `v select "Type" "One-time"`, `v select "Status" "Success"`, `v fill "Search tasks" "login"`, `v wait "verify/web"`, `v gone "verify/reports"`, `v capture search-history/combined`, `v select "Status" "Failed"`, `v wait "No matches."` and `v capture search-history/no-matches`. The task has to match all three, so `Failed` has no matches.
- **Check that symbols aren't wildcards.** Run `v select "Type" "All types"`, `v select "Status" "All statuses"`, `v fill "Search tasks" ""`, `v wait "Page 1 of 2"`, `v fill "Search tasks" "%"` and `v wait "No matches."`. Nothing matches.
- **Check the API.** Run `v api GET "/tasks?search=login&status=success&scheduled=false"` and `v logs browser`. The API returns one task. The log has the same search with the same filters.
- **Use a task without a title or repository.** Its system prompt isn't searched. Run `v api POST /tasks '{"instruction":"Write notes","system_prompt":"Zebra rules","schedule":"0 9 * * 1","model":"verify/verify-model"}'`, `v fill "Search tasks" ""`, `v wait "Page 1 of 2"`, `v fill "Search tasks" "zebra"`, `v wait "No matches."`, `v api GET "/tasks?search=zebra"`, `v fill "Search tasks" "NOTES"`, `v wait "Select all on this page"`, `v gone "No matches."`, `v capture search-history/no-repository`, `v open "Write notes"`, `v wait "System prompt"`, `v capture search-history/no-repository-page`, `v click link "Scheduled Write notes"` and `v wait "System prompt"`. The API finds nothing for `zebra`. The history, the page's heading and the sidebar show `Write notes`.
- **Set up chats.** Run `v api POST /chats '{"message":"Explain Docker","model":"verify/verify-model"}'` and `v api POST /chats '{"message":"Fix the build","repo":"verify/docker","model":"verify/verify-model"}'`. Each chat streams its first reply and returns 200.
- **Start from the history.** Run `v click link "All tasks"`, `v click link "Create task"`, `v wait "Task options"`, `v click link "All chats"`, `v click link "Start chat"` and `v wait "Connect GitHub to choose repositories"`. Each opens its new page.
- **Search the chats.** Run `v click link "All chats"`, `v wait "verify/docker"`, `v fill "Search chats" "docker"`, `v wait "verify/docker"`, `v api GET "/chats?search=docker"` and `v capture search-history/chats`. Both chats are shown, one for its title and the other for its repository.
- **Filter the chats.** Run `v select "Repository" "Without a repository"`, `v gone "verify/docker"`, `v wait "Explain Docker"`, `v capture search-history/chats-without`, `v select "Repository" "With a repository"`, `v wait "verify/docker"`, `v capture search-history/chats-with`, `v open "Fix the build"` and `v wait "Stub reply: ok" 30`. Each filter only shows its own chat, which can be opened.
- **Use a small window.** Run `v resize 480 600`, `v click button "Menu"`, `v click link "All tasks"`, `v wait "Page 1 of 2"` and `v capture search-history/small`. The search fills its own row, both filters share the row under it evenly, and nothing is wider than the window.

## Gotchas

- These steps don't open a task with a repository but no title. `manage-tasks/details` shows that its heading is the instruction's first line.
- The search starts a moment after the last key. Wait for a result that's only there after the search. `v gone` can pass too early, while the results are loading.
- The sidebar's recent lists also have titles and instructions, so `v wait` and `v gone` can match those. Here, only the results have repository names. Check the screenshots too.
- Only the case of English letters (A to Z) is ignored.
- Search matches only the primary repository. A task with several repositories is stored with the first as `repo`; the others are not searched. This is a product limitation, not a harness gap.
- Messages inside chats and tasks' system prompts aren't searched.
- The search and filters are cleared when another page opens.
- `Scheduled` is both a type and a status. As a status, it means that the task hasn't had its first run.
