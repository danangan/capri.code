---
name: verify-capri
description: Drives the Capri desktop app's real React UI, API, LLM gateway, worker and SQLite database in an isolated headless run, and captures evidence. Use to prove that a change to chats, tasks, runs, schedules, settings, the UI or the backend works for a user. Doesn't cover the Tauri shell, Lima VMs, `cleanup-sandboxes` or GitHub.
---

# Verify Capri

**Never use `run.sh`, `pnpm run app:dev` or the installed app for verification.** They use the user's data in `~/.capri` or `~/.capri-dev`, and launching can upgrade its database. Only drive runs you started.

| Real | Replaced or blocked |
| --- | --- |
| React UI (Vite, headless Chrome) | Tauri shell and WebView: [tauri-shim.js](scripts/tauri-shim.js), which streams API responses as Tauri's HTTP plugin does |
| API, LLM gateway, token check, worker, chat replies and task runs (the Python backend, run from the checkout) | LLM provider: [fake-llm.mjs](scripts/fake-llm.mjs), seeded as the `verify` provider |
| Agent loop, calculator tool and API integrations' discovery | GitHub: not set up<br>APIs the agent calls: not set up |
| SQLite (SQLCipher) and secret encryption | Lima: the stub never asks for a sandbox |

Each run has its own home folder, database, token, Lima folder and ports, so runs with different names can be used at the same time. The backend doesn't get your environment variables or load `.env`. Its proxy settings block requests to other computers, but only for clients that use them. This isn't an OS sandbox: **don't add stub scenarios that run commands, turn off the app's sandbox, or enter real keys.**

## Launch

Requires macOS, Node.js 20+, Google Chrome, [uv](https://docs.astral.sh/uv/) and [Lima](https://lima-vm.io/). Chats and tasks fail without `limactl` on the `PATH`, even though the stub never uses a sandbox. For a new checkout, from the repo root:

```sh
(cd ui && pnpm install --frozen-lockfile)
(cd .claude/skills/verify-capri && npm ci --ignore-scripts)
```

Start each Bash call from the repo root with this, since shell functions aren't kept between calls. Use your own run name (1-16 of `a-z`, `0-9`, `-`). `set -e` matters: otherwise, a failed step can be followed by a misleading capture.

```sh
set -euo pipefail
v() { .claude/skills/verify-capri/scripts/verify.mjs --run my-run "$@"; }
```

```sh
v up
```

It runs `uv sync --frozen` in `backend/`, then, with the backend's `.venv` Python, `capri.main db migrate`, and starts the backend as the LLM gateway, API and worker. `v db` uses `capri.dbquery`. Never copy the user's database.

It's ready when `v up` prints JSON, usually in under a minute. By then, the database has the stub provider `verify`, whose models are `verify/verify-model` and `verify/verify-model-2`, the worker has logged `Worker ready`, and the UI's main navigation is visible. If it fails, it cleans up and prints where the logs are. If `logs/supervisor.log` says `browser has been closed`, Chrome failed to start: run `v down`, then `v up` again.

To stop it, see [Cleanup](#cleanup).

## Doctor

```sh
v doctor
```

Run it after launch, before capturing final evidence, and whenever something looks wrong. It only reads, and exits with 1 if a check fails. It checks the processes, API port, backend's Python, token, source and the gateway's endpoint file.

If `source is unchanged since launch` fails, someone edited `backend/src` or `ui/src`. Run `v down`, then `v up`, and repeat the journey. The API and worker keep the code they started with.

## Drive

To check for regressions, run the [end-to-end tests](../../../ui/e2e/README.md) instead: `pnpm test:e2e` from `ui/` covers every journey in the [feature map](features/README.md) and costs no tokens. Drive a run by hand to explore a change the tests don't cover yet, then add a test for it.

Run `v` without a command to list the commands.

```sh
v click link "New chat"        # ARIA role and exact name
v open "Sum job"               # Link in the main area that contains this text
v fill "Message" "Hello"       # Exact label
v select "Status" "Failed"     # Exact labels of the list and option
v press Enter
v wait "Stub reply: ok" 30     # Not case-sensitive, and matches part of the text
v snapshot                     # Shows roles and names
v fail GET /skills 3           # The page's next request to it fails after 3 seconds
v delay GET /skills 3          # Its next one is sent after 3 seconds
v respond GET /repos '[...]'   # Its next one gets this JSON with status 200
v restart worker 15            # SIGTERM, migrate, then start it after 15 seconds, as an app update does
```

`v fail`, `v delay` and `v respond` are only for requests from the page, not `v api`. Each is used once, in order. Use `v respond` only for data the run can't have, such as GitHub repositories. If the page is also polling that path, add the start of the query, such as `/tasks?limit=100`.

Text in the user's message or the task's instruction chooses the stub's response:

| Text | Response |
| --- | --- |
| `[calc]` | Calls the real calculator, then replies `Stub reply: calculator returned 42` |
| `[code]` | Replies with Markdown that has a code block and a link, starting with `Stub reply: code` |
| `[api]` | Calls `discover_api_integrations` and replies `Stub reply: APIs …` with what it returned, or `Stub reply: no API integrations` if the agent doesn't have the tool |
| `[skill]` | Searches with `find_skills`, gets `review-code` with `load_skills`, then replies with its instructions, or with `Stub reply: no skills` if there are no skills |
| `[secrets]` | Calls `list_secrets` and replies `Stub reply: secrets …` with what it returned, or `Stub reply: no secrets` if the agent doesn't have the tool, which it gets only when secrets are saved |
| `[tasks]` | Calls `list_tasks` and replies `Stub reply: tasks …` with what it returned, or `Stub reply: no task tools` if the agent doesn't have the tool. Both a task run and a chat get it |
| `[create-task]` | Calls `create_task` for a one-time task in `example/repo` and replies `Stub reply: created …` with what it returned, or `Stub reply: no task tools` if the agent doesn't have the tool, which only a chat gets |
| `[slow]` | Waits 2 minutes, then replies `Stub reply: slow` |
| `[fail]` | Returns an error: `Stub LLM failure` |
| A chat's title request, after its first successful reply | Replies with the first line of the chat's first message, so the title stays the same. It's logged as `title` |
| Anything else | Replies `Stub reply: ok` |

## Evidence

`v up` prints the run's `artifacts` folder, `.claude/skills/verify-capri/artifacts/<run>-<time>/`. Git ignores it.

- `v capture <feature>/<step>` saves a screenshot and the ARIA tree.
- `actions.jsonl` has every page, `api`, `db` and `logs` command, with its result or error. It doesn't include `doctor`, so report that output separately.
- `logs/` is added by `v down`.

Proof must:

- Use the UI path being tested. Only use `v api` for setup the feature file allows, or to check results.
- Capture the action as well as its result.
- Check side effects with `v db`, `v api` or `v logs`, not only the page. `v db` is read-only and prints the rows as JSON.
- Cover every entry point that the change affects. Report the ones you couldn't reach, with the command and error.
- Say that the Tauri shell was replaced.

For `ui/src-tauri` changes, also run `(cd ui/src-tauri && cargo build --locked)`. **These remain unverified:** the native window (including its title bar's theme) and WebKit, the token the Rust shell creates, Tauri's HTTP plugin and permissions, starting, restarting and stopping the sidecars from the app, opening external links, and packaged builds. Those need a separate macOS user account or Mac, so the user's data isn't used.

## Cleanup

Always run this, including after a failure:

```sh
v down
```

It stops only this run's processes, copies their logs to the evidence, then deletes the run's temporary folder. If the supervisor crashed, it finds the backend processes by their working directory. If it can't stop everything, it reports an error and deletes nothing. With a task or reply in progress, this takes about 10 seconds. The evidence is kept.

Never stop processes by name. The user or another agent may be running the app or its tests.

## Helpers

[verify.mjs](scripts/verify.mjs) is the only script to run directly. It starts [supervisor.mjs](scripts/supervisor.mjs), which owns the browser, UI, backend and stub. They share [common.mjs](scripts/common.mjs), and the page reaches the API through [bridge.mjs](scripts/bridge.mjs), the stand-in for the Tauri shell. The end-to-end tests use `v up --no-page`, which starts everything but the browser, and open the page with Playwright through the same bridge.
