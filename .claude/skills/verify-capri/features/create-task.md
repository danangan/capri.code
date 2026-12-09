# Create a task

A user can give the agent one-time or scheduled work, with an optional timeout under `Advanced`. The agent works out what the task needs: an answer, a review, a plan, a change, or something else. Repositories are optional and can be multiple, and a system prompt can replace the default instructions. **In this setup, the repository picker has no GitHub repositories, so selecting one can't be completed.**

## Sub-features

- `task-general` creates a task with no repository.
- `task-advanced` hides the timeout and system prompt until `Advanced` is opened.
- `task-blank` needs an instruction that isn't blank.
- `task-title` gives the task an optional title.
- `task-model` uses the chosen model.
- `task-timeout` sets the run's timeout, 15 minutes by default.
- `task-create-scheduled` creates an hourly, daily, weekly or monthly task.
- `task-repository` chooses one or more GitHub repositories, optionally.

## How to get to it (user POV)

- Choose `New task` in the sidebar. It's also the first page when the app opens, and the page shown after deleting a task.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- For `task-repository`, GitHub set up with access to a repository. **This isn't available.**

Steps:

- **Open the form.** Run `v click link "New task"`, `v wait "verify-model (default)"`, `v wait "Repositories (optional)"` and `v capture create-task/start`. `Advanced` is closed, and `Create task` is disabled with `Add an instruction first.`
- **Enter the task.** Choose another model too. Run `v click combobox "Model"`, `v click option "verify-model-2"`, `v fill "Title (optional)" "Haiku"` and `v fill "Instruction" "Write one [calc]"`. `Create task` is now enabled, even with no repository.
- **Open Advanced.** Run `v click-text "Advanced"`, `v wait "Timeout (minutes)"`, `v fill "System prompt (optional)" "You write haikus. Keep {braces} as they are."` and `v capture create-task/advanced`. The timeout is 15 by default, and the repository stays optional.
- **Create it.** Run `v click button "Create task"`, `v wait "Haiku"`, `v wait "Stub reply: calculator returned 42" 90`, `v click-text "Custom system prompt"`, `v wait "Keep {braces} as they are."` and `v capture create-task/created`. Its page opens, with the title, system prompt and result, but no repository.
- **Check what was saved and sent.** Run `v db "SELECT title, system_prompt, repo, repos FROM tasks"` and `v logs llm`. `repo` is `null` and `repos` is `[]`. Both `calc` requests used `verify-model-2`. The agent has `run_github_command` and `call_github_api` even without a repository.
- **Create a scheduled one.** Run `v click link "New task"`, `v wait "verify-model (default)"`, `v fill "Instruction" "Scheduled haiku"`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v click button "Scheduled"`, `v wait "Every day at 09:00"`, `v click button "Create task"`, `v wait "Next run"`, `v capture create-task/scheduled` and `v db "SELECT schedule FROM tasks WHERE schedule IS NOT NULL"`. It has no runs yet, and its schedule is `0 9 * * *`.
- **Choose a model and other schedules.** Run `v click link "New task"`, `v wait "verify-model (default)"`, `v click combobox "Model"`, `v click option "verify-model-2"`, `v fill "Instruction" "Weekly haiku"`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v click button "Scheduled"`, `v click button "Hourly"`, `v select "Minutes past the hour" ":15"`, `v wait "Every hour at :15"`, `v click button "Monthly"`, `v select "Day" "Last day"`, `v wait "Every month on the last day at 09:00"`, `v click button "Weekly"`, `v click button "Wednesday"`, `v fill "Time" "10:30"`, `v wait "Every Monday, Wednesday at 10:30"`, `v capture create-task/weekly-form`, `v click button "Create task"`, `v wait "Next run"`, `v capture create-task/weekly` and `v db "SELECT model, schedule FROM tasks WHERE instruction = 'Weekly haiku'"`. The summary matches each schedule. The task is saved with `verify-model-2` and `30 10 * * 1,3`.
- **Leave the instruction blank.** Run `v click link "New task"`, `v wait "verify-model (default)"`, `v fill "Instruction" "   "`, `v click-text "Advanced"`, `v fill "System prompt (optional)" "Be brief"`, `v snapshot`, `v capture create-task/blank` and `v api POST /tasks '{"instruction":"  ","system_prompt":"Be brief","model":"verify-model"}'`. `Create task` is disabled, and the API returns 422 for the blank instruction. Without `model` the API also returns 422: a task always needs one, and the form preselects the LLM server's default.
- **Choose a repository.** Open the list. Run `v click link "New task"`, `v wait "Repositories (optional)"`, `v capture create-task/repository` and `v click combobox "Repositories (optional)"`. With no GitHub settings, it says `Connect GitHub to choose repositories.` and the list has no options, so a repository can't be selected here. Report `task-repository` as unreachable, with that prerequisite.

## Gotchas

- Hourly, monthly and weekly schedules are saved, not only previewed.
- Choosing repositories needs GitHub, so it's part of `task-repository`. Tasks have no base branch field: the agent works from each repository's default branch unless the instruction names another.
- The GitHub API address can't be changed, and verification must not use the user's GitHub settings. To cover `task-repository`, the backend needs a setting for that address and the skill needs a GitHub stub. `test_prompts.py` covers the prompts and tools with a repository.
- Creating a task with `v api` doesn't prove that this form works.
- The stub LLM doesn't follow system prompts. This only shows what it was sent.
- The time zone is the browser's, so it depends on the computer.
