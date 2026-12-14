# Create a task

A user can give the agent one-time or scheduled work, with an optional timeout under `Advanced`. The agent works out what the task needs: an answer, a review, a plan, a change, or something else. Repositories are optional and can be multiple, and a system prompt can replace the default instructions. **The repository picker needs a stubbed repository list, as described below.**

## Sub-features

- `task-general` creates a task with no repository.
- `task-advanced` hides the timeout and system prompt until `Advanced` is opened.
- `task-blank` needs an instruction that isn't blank.
- `task-title` gives the task an optional title, under the instruction.
- `task-shortcut` creates the task with ⌘↵ (or Ctrl+Enter) in the instruction, which is focused when the page opens.
- `task-model` uses the chosen model.
- `task-timeout` sets the run's timeout, 15 minutes by default.
- `task-create-scheduled` creates a task every N minutes, every N hours, daily, or weekly on chosen days. A summary at the top of the schedule says when it runs.
- `task-timezone` saves a scheduled task's time zone, and stores `UTC` when the request sends none or an empty one.
- `task-repository` chooses one or more GitHub repositories, optionally.

## How to get to it (user POV)

- Choose `New task` in the sidebar. It's also the first page when the app opens, and the page shown after deleting a task.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- For `task-repository`, stub `GET /repos`; GitHub isn't set up.

Steps:

- **Open the form.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v wait "Repositories (optional)"` and `v capture create-task/start`. `Advanced` is closed, and `Create task` is disabled with `Add an instruction first.`
- **Enter the task.** Choose another model too. Run `v click combobox "Model"`, `v click option "verify-model-2"`, `v fill "Title (optional)" "Haiku"` and `v fill "Instruction" "Write one [calc]"`. `Create task` is now enabled, even with no repository.
- **Open Advanced.** Run `v click-text "Advanced"`, `v wait "Timeout (minutes)"`, `v fill "System prompt (optional)" "You write haikus. Keep {braces} as they are."` and `v capture create-task/advanced`. The timeout is 15 by default, and the repository stays optional.
- **Create it.** Run `v click button "Create task"`, `v wait "Haiku"`, `v wait "Stub reply: calculator returned 42" 90`, `v click-text "Custom system prompt"`, `v wait "Keep {braces} as they are."` and `v capture create-task/created`. Its page opens, with the title, system prompt and result, but no repository.
- **Check what was saved and sent.** Run `v db "SELECT title, system_prompt, repo, repos FROM tasks"` and `v logs llm`. `repo` is `null` and `repos` is `[]`. Both `calc` requests used `verify-model-2`. The agent has `run_github_command` and `call_github_api` even without a repository.
- **Create one with the keyboard.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v fill "Instruction" "Shortcut job [calc]"`, `v press Control+Enter` and `v wait "Stub reply: calculator returned 42" 90`. The task is created and its page opens.
- **Create a scheduled one.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v fill "Instruction" "Scheduled haiku"`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v click button "Scheduled"`, `v wait "Every day at 09:00"`, `v click button "Create task"`, `v wait "Next run"`, `v capture create-task/scheduled` and `v db "SELECT schedule FROM tasks WHERE schedule IS NOT NULL"`. It has no runs yet, and its schedule is `0 9 * * *`.
- **Choose a model and other schedules.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v click combobox "Model"`, `v click option "verify-model-2"`, `v fill "Instruction" "Weekly haiku"`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v click button "Scheduled"`, `v select "Repeats" "Every few hours"`, `v select "Every" "6 hours"`, `v wait "Every 6 hours"`, `v wait "Starting from 00:00"`, `v select "Repeats" "Every week"`, `v click-text "Weekdays"`, `v wait "Every weekday at 09:00"`, `v click button "Tuesday"`, `v click button "Thursday"`, `v click button "Friday"`, `v fill "Time" "10:30"`, `v wait "Every Monday, Wednesday at 10:30"`, `v capture create-task/weekly-form`, `v click button "Create task"`, `v wait "Next run"`, `v capture create-task/weekly` and `v db "SELECT model, schedule FROM tasks WHERE instruction = 'Weekly haiku'"`. The summary matches each schedule. The task is saved with `verify/verify-model-2` and `30 10 * * 1,3`.
- **Choose every N minutes.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v fill "Instruction" "Minutes haiku"`, `v click button "Scheduled"`, `v select "Repeats" "Every few minutes"`, `v select "Every" "5 minutes"`, `v wait "Every 5 minutes"`, `v wait "Starting from :00"`, `v capture create-task/minutes-form`, `v click button "Create task"`, `v wait "Next run"`, `v capture create-task/minutes` and `v db "SELECT schedule FROM tasks WHERE instruction = 'Minutes haiku'"`. Interval schedules start from :00 or 00:00, not from when they're saved. The task is saved with `*/5 * * * *`.

- **Leave the time zone empty.** The API stores `UTC` rather than an empty one. Run `v api POST /tasks '{"instruction":"No zone","schedule":"0 9 * * *","timezone":"","model":"verify/verify-model"}'`, `v db "SELECT timezone, next_run_at IS NOT NULL AS has_next_run FROM tasks WHERE instruction = 'No zone'"`, `v api POST /tasks '{"instruction":"No zone","schedule":"0 9 * * *","timezone":"   ","model":"verify/verify-model"}'` and `v api GET /tasks`. The task is saved with timezone `UTC` and a next run, and the whitespace-only zone is rejected with `422`.
- **Leave the instruction blank.** Run `v click link "New task"`, `v wait "verify/verify-model (default)"`, `v fill "Instruction" "   "`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v snapshot`, `v capture create-task/blank` and `v api POST /tasks '{"instruction":"  ","system_prompt":"Be brief","model":"verify/verify-model"}'`. `Create task` is disabled, and the API returns 422 for the blank instruction. Without `model` the API also returns 422: a task always needs one, and the form preselects the saved default model while the server lists it, or else the first one.
- **Choose a repository.** Stub the repository list, then pick one. Open another page first, since the form only asks for the repositories when it opens, then stub them while it's closed: `v click link "All chats"`, `v wait "No chats yet."`, then `v respond GET /repos '[{"full_name":"verify/example","default_branch":"main"},{"full_name":"verify/api","default_branch":"develop"}]'` twice (development requests it twice when the form opens), then `v click link "New task"`, `v wait "Repositories (optional)"`. Then run `v click combobox "Repositories (optional)"`, `v click option "verify/example"`, `v press Escape`, `v wait "verify/example"`, `v fill "Instruction" "Repository job [calc]"`, `v click button "Create task"`, `v wait "Repository job [calc]"`, `v wait "Stub reply: calculator returned 42" 90`, `v capture create-task/repository` and `v db "SELECT repo, repos FROM tasks WHERE instruction = 'Repository job [calc]'"`. The task keeps `verify/example` as both `repo` and the first of `repos`, and runs.

## Gotchas

- Hourly and weekly schedules are saved, not only previewed.
- The API only accepts the schedules the form offers: it returns 422 for a day of the month (`0 9 15 * *`) or every N weeks (`0 9 * * 1/2`). A task saved with one before keeps it when edited, and its form shows the cron.
- Choosing repositories uses `v respond` because GitHub isn't set up. Tasks have no base branch field: the agent works from each repository's default branch unless the instruction names another.
- The GitHub API address can't be changed, and verification must not use the user's GitHub settings. The repository list comes from the stub; the agent's GitHub tools are still covered by `test_prompts.py`.
- Creating a task with `v api` doesn't prove that this form works.
- The stub LLM doesn't follow system prompts. This only shows what it was sent.
- The time zone is the browser's, so it depends on the computer. The form always sends one, so the empty-string case is only reachable through `v api`.
