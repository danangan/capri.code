# Capri verification map

Read this before driving the app, then follow the matching feature file.

## Baseline preconditions

- Define `v` as shown in [SKILL.md](../SKILL.md#launch), with your own run name.
- Use a new run for each feature file: `v up`, then `v doctor` with every check `ok`.
- Unless the file says otherwise, the run has no chats or tasks. It has the `verify` provider (the stub LLM's URL and key) but no GitHub settings, and its sandbox setting is on.
- Never drive a run you didn't start.
- [feature.json](../../../../feature.json) at the repo root hides features in the UI only; the API still serves them. None are hidden now. Report steps that need a hidden feature as unreachable, naming its flag. Don't change the file to reach them.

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
- [Secrets](./secrets.md): saving, changing and deleting values under environment variable names, without their values being shown again.
- [Interrupted work](./interruptions.md): runs that continue after the worker restarts, and chat replies cut off by the API restarting.
- [Search the history](./search-history.md): searching and filtering chats and tasks, and task titles.
- [Bulk delete](./bulk-delete.md): selecting and deleting several chats or tasks, and keeping ones that are running.
- [Skills](./skills.md): adding, rescanning and removing skill folders, and using their skills.
- [Menu](./menu.md): new chats and tasks, skills, the pinned and recent lists, usage and settings at the bottom, and the settings tabs.
- [Links](./links.md): `capri://task/{id}`, `capri://run/{id}` and `capri://chat/{id}` links, the pages they open, and ids that no longer exist.
- [Theme](./theme.md): system, light and dark themes, code blocks and small windows.
- [Usage](./usage.md): total and daily tokens over 7, 14 or 30 days.
- [Settings](./settings.md): LLM provider, saved keys, a GitHub token and the sandbox warning.
