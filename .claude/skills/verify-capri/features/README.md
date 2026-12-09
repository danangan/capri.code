# capri verification map

Read this before driving the app, then follow the matching feature file.

## Baseline preconditions

- Define `v` as shown in [SKILL.md](../SKILL.md#launch), with your own run name.
- Use a new run for each feature file: `v up` (or `v up --backend go` for [Backend](./backend.md)), then `v doctor` with every check `ok`.
- Unless the file says otherwise, the run has no chats or tasks. It has the stub LLM server's settings but no GitHub settings, and its sandbox setting is on.
- Never drive a run you didn't start.
- [feature.json](../../../../feature.json) at the repo root hides features in the UI only; the API still serves them. Skills are hidden now. Report steps that need a hidden feature as unreachable, naming its flag. Don't change the file to reach them.

## Driving conventions

- Run each file's steps in order, with `set -euo pipefail`. Keep names and values as written.
- Use ARIA roles, exact names and labels. Find new ones with `v snapshot`.
- Wait for a result before capturing it.
- Allow 90 seconds for a task to start. An idle worker looks for tasks every minute.

## Proof and skip reporting

- Follow the [proof standards](../SKILL.md#evidence), and include the sub-feature ID and entry point with each result.
- Check changes to data with `v db` or `v api` as well as in the UI.
- If a step can't be done, report its command, error and missing precondition as a failure. Don't count another path as proof of it.
- Run `v down`, then check that the evidence is still there.

## Feature entry contract

Each feature file has a title and a paragraph describing what the user sees, then four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.mjs` and `Gotchas`. Driving starts with `Preconditions:`, then pairs each user action with exact commands and a visible result.

Only describe user paths, stable handles, required state, commands and proof, not how the code works.

## Features

- [Chat](./chat.md): new chats, follow-up messages, tool steps, failures, history and deletion.
- [Create a task](./create-task.md): one-time and scheduled tasks with a system prompt, a timeout, one or more repositories, and choosing a model. The repository list is stubbed.
- [Manage tasks](./manage-tasks.md): the task page, history, results, logs, run filters, failures, editing, cancelling, retrying, schedules and deletion.
- [API integrations](./api-integrations.md): adding APIs with an encrypted bearer token, the agent discovering them, duplicate names and deleting them.
- [Interrupted work](./interruptions.md): runs that continue after the worker restarts, and chat replies cut off by the API restarting.
- [Upgrade a database](./upgrade.md): data from an older version, interrupted and queued work, and the backup.
- [Search the history](./search-history.md): searching and filtering chats and tasks, and task titles.
- [Bulk delete](./bulk-delete.md): selecting and deleting several chats or tasks, and keeping ones that are running.
- [Skills](./skills.md): finding skills in files, reviewing, saving and replacing them, and using them. **GitHub can't be reached.**
- [Menu](./menu.md): new chats and tasks, the settings submenu, skills, and the recent lists.
- [Theme](./theme.md): system, light and dark themes, code blocks and small windows.
- [Settings](./settings.md): LLM server, saved secrets, a GitHub token and the sandbox warning.
- [Backend (Go)](./backend.md): the Go API, worker, chats, tasks, secrets and restarts. **The Tauri backend selector itself isn't driven.**
