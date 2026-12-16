# Capri desktop app

[Tauri](https://v2.tauri.app) app with a React frontend. The Python [backend](../backend) has three processes: the API (on `127.0.0.1`, at a free port the app chooses each time it starts), the LLM gateway (also on `127.0.0.1`) and the worker, each restarted if it stops. The API runs with the app, and the gateway and worker as [launchd agents](#sidecars) that keep running after you quit. Only tested on Apple silicon Macs.

## Development

Requires Node.js 22.19 or later (`nvm use` picks it from [.nvmrc](../.nvmrc)), [pnpm](https://pnpm.io/installation), [uv](https://docs.astral.sh/uv/), [Lima](https://lima-vm.io) (unless the sandbox is off), `backend/.env`, and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/), including Rust through rustup.

```sh
pnpm install
pnpm run app:dev
```

[run.sh](../run.sh) does the same, installing packages only if needed.

This runs the backend from source with `uv run`. Restart the app to apply backend changes. It keeps its data in `~/.capri-dev` and installs its own worker agent, so it can run next to the built app.

## Build

```sh
pnpm run app:build  # output: src-tauri/target/release/bundle
```

This also packages the backend with PyInstaller ([build-sidecar.sh](scripts/build-sidecar.sh)), for the current Mac's architecture only.

To build and package the app as a macOS DMG and PKG, see [build](../build/README.md):

```sh
cd ../build && uv run package
```

The built app needs Lima, unless the sandbox is off. It doesn't include `.env`. On macOS, put it in `~/Library/Application Support/com.capri.desktop/`. Set `CAPRI_ENV_FILE` to use a different `.env`. After changing `.env`, restart the app.

## Landing page

Standalone marketing pages live in [landing-page](landing-page): the landing page and the get-started guide. They reuse the app's components, theme, and fonts, and have their own Vite entries.

```sh
pnpm run landing:dev     # http://localhost:5174
pnpm run landing:build   # landing-page/dist
```

See [landing-page/README.md](landing-page/README.md) for the section outline and references.

## Chat

Each chat keeps its messages, tool results and files. Long chats are summarized to fit the model's context window. The repository is optional; without one, the agent has no GitHub tools. With one, it's told to only commit, push or open pull requests when you ask, but nothing enforces that. A pull request it opens ends with `Authored by: Capri` and a `capri://chats/{id}` link to the chat.

Replies run in the API, at the same time as tasks and as each other. Quitting the app stops a reply, which is saved as interrupted. With the sandbox on, a reply that needs a VM starts one and deletes it afterwards, so packages installed outside the chat's folder aren't kept. Each reply and the task can have a VM running at the same time, so several busy chats use more memory.

## Sidebar

The sidebar lists the five most recent chats and tasks. Use **Options** next to one, then **Pin**, to keep it in **Pinned items** above the recent lists. Chats and tasks share that list in the order they were pinned, and you can drag pinned items to reorder them. The section is hidden when nothing is pinned. Use **Unpin** to remove an item from it, or **Delete** to delete the chat or task. You can also pin or unpin a chat or task from its own **⋯** menu on the detail page (chats also offer rename there). Pins are saved in the database, so they remain after restarting the app.

## Theme

Choose System, Light or Dark in the sidebar. It's saved in the app's `localStorage`, and also changes the title bar (see [theme.ts](src/lib/theme.ts)). The colors are in [index.css](src/index.css).

**Settings → General** shows the running backend's version in the **About** section (`GET /healthz`). Source builds, which have no release version, show **Development build** instead.

## Skills

Skills are instructions for certain kinds of work, in `SKILL.md` files with a `name` and `description` in their front matter. Add the folders that have them on the Skills page, with **Browse…** or by pasting the path. Capri indexes the folders' names, descriptions and file locations, and reads a skill's file only when the agent uses it, so edits show right away. Skills are listed alphabetically, ten per page; **Search skills** matches their names and descriptions. After adding or removing a `SKILL.md`, choose **Rescan folders**: each skill shows when a scan last saw it, and a `SKILL.md` the last scan left out is listed above the folders, with the reason, until a scan picks it up.

The agent lists (`list_all_skills`) and searches (`find_skills`) them by name and description, and reads one when it picks it (`load_skills`), so adding many doesn't weigh on every reply. The agent also sees the other files in a skill's folder, and can read the text ones, such as references. They stay on your Mac, so it can't run a skill's scripts. Skills can ask it to run commands, so only add ones from people you trust, and read them first.

## Usage

The **Usage** page in the sidebar adds up the tokens your tasks and chats used, from the `input_tokens` and `output_tokens` the LLM provider reports for each run and each reply. **Total tokens used** is the total so far, and **Per day** is a bar for each UTC day, with the one you point at in a tooltip. Counts are shortened to `k`, `M`, `B` or `T` (`ui/src/lib/tokens.ts`), with one decimal place below 100 and none above, so a billion and a bit reads `1.2B`.

Choose the last **7 days**, **14 days** or **30 days**, and the chart follows. A day with no use is a zero bar rather than a gap, so a quiet day is easy to spot. The page asks the API ([api/router/usage.py](../backend/src/capri/core/api/router/usage.py)) every 30 seconds, so a run that ends shows up without a reload. The total covers everything, whatever range you pick.

Switching the range loads it right away, and until its numbers arrive the page keeps the last range's, dimmed, with **Loading the last 14 days…** in place of the subtitle, so you can tell the numbers on screen aren't the ones you asked for. A range that fails to load shows the retry instead.

A task's runs count on the day each run started, not on the day the task was created, and a chat counts on the day you started it, with its tokens added as its replies go, so a long chat across midnight all lands on its first day.

## Settings

Set up the LLM providers, GitHub token, updates, the quit warning and sandbox on the app's Settings page. Changes apply without a restart, but a running task keeps its current provider and sandbox. The other settings are in `.env`.

**LLM providers** lists the OpenAI-compatible servers the agent can use, each with a name, API URL and API key. Add as many as you like: a model is picked as `provider/model`, such as `anthropic/claude-opus`, and the dropdown groups them under each provider. The key is never shown again, and changing a provider's URL asks for it again, so a saved key can't be sent to another server. The API and worker reach the providers through the LLM gateway, so they never hold a key ([pkg/llm_gateway](../backend/src/capri/core/llm_gateway)).

**Quitting** is on by default: closing the window or choosing **Quit** while a task or a chat reply is running asks first, since quitting interrupts it. **Quit** goes ahead, **Cancel** keeps the app open with the work still running, and **Don't show me again** turns the warning off for later quits. Turn **Warn me before quitting** back on to get it again. The app asks the API's `GET /status`, which is `running` while a task run is `running` or `cancelling`, or a chat reply is in flight, and the answer is saved as `quit_warning` in the user config. The dialog is in the UI ([QuitWarning.tsx](src/components/app/QuitWarning.tsx)) because a native one has no checkbox; the shell asks for it, waits for the page to show it, and quits when the page says so ([main.rs](src-tauri/src/main.rs)).

**Updates** is on by default. A built app checks GitHub's latest stable release once every 24 hours after launch and shows a dialog when it finds a newer version. **Update now** downloads the signed archive, replaces the app and relaunches; **Not now** and **Remind me next time** leave it unchanged. The latter waits for the next scheduled check. Turn off **Check for updates automatically** to stop the checks. Source builds skip them. Release signing is described in [build/README.md](../build/README.md#updater-signing).

### Context windows

Each chat and task uses its model's context window ([context_window.py](../backend/src/capri/core/llm/context_window.py)): the one set under **Settings → Agent → Context windows**, else the one the LLM provider reports for the window it runs with, else 200,000 tokens. Overrides are keyed by the full `provider/model` id. Reported windows are cached for a minute. They come from `max_model_len` (vLLM, SGLang) or `context_length` (OpenRouter) in `/v1/models`, Ollama's `/api/ps`, LM Studio's `loaded_context_length`, and llama.cpp's `/props`. A model's trained maximum isn't used, since a server often runs with less. Ollama and LM Studio only report loaded models.

### Secrets

These are for other features to use, such as integrations. A secret is saved under the name of an environment variable, encrypted like the [providers' API keys](#data), and the API never returns it. Its name is in the environment of the agent's commands in the [sandbox](#sandbox), and the agent is told the name but never the value. With the sandbox off, the secrets aren't set, since those commands can still read the database and its key file.

### API integrations

An API integration lets the agent call an API: its name, description, base URL and a bearer token, which is stored encrypted. The agent calls it with `curl` in the sandbox, and only under its base URL ([api_integration.py](../backend/src/capri/core/agent/tools/api_integration.py)). Every integration can be used in every chat and task, from the next task or chat reply.

### Sandbox

Each task's or chat's files are in `~/.capri/sandbox/<id>` (`~/.capri-dev/sandbox/<id>` in development). Deleting a chat deletes its folder and VM. By default, commands run as root in its own Lima VM, where that's the only shared folder, mounted at `/Users/capri/.capri/sandbox/<id>` so the agent doesn't see your macOS username. When the sandbox is off, commands run directly on your computer, starting in that folder. **The folder doesn't limit the agent then:** it can read, change or delete anything you can, including your saved keys. Only turn the sandbox off for repositories and models you trust.

VMs are clones of a Debian 13 base VM (`capri-base-<hash>`, `capri-dev-base-<hash>` in development) with Python, Go, Node.js, Rust and common build tools. The first sandbox builds it, which takes a few minutes. To change what's installed, edit [base.yaml](../backend/src/capri/core/sandbox/base.yaml). The next sandbox then builds a new base VM and deletes the old one.

With the sandbox off, commands don't get the backend's environment variables, and git doesn't use your git config. Your Bash login files (such as `~/.bash_profile`) still run, so anything they set is available. Task folders aren't deleted, and background processes can keep running after a task.

## Data

Tasks, chats, their queues and the settings above are in one SQLite database, `~/.capri/data/capri-go.db`. Development uses `~/.capri-dev/data/capri-go.db`, so the two can run at the same time. The app picks the root with `CAPRI_DATA_DIR`; set `CAPRI_GO_DATABASE_PATH` to change just the database, but keep it on a local disk because SQLite's file locks can be unreliable on network drives.

When an update changes how tasks, runs, logs or integrations are stored, the app upgrades the database (`db migrate`) before it starts the API and worker. It first backs up the whole database to `capri-go.db.before-<version>` in the same folder, which you can delete once everything works. If the upgrade fails, nothing changes. Older versions of the app can't open an upgraded database. To go back to one, quit the app and replace the database with the backup. This loses any changes made since the upgrade.

The providers' API keys, GitHub token and other saved secrets are encrypted (AES-GCM) with a key derived from a random salt in the database and `capri-go.key`, a random key file next to it. The gateway's URL and token are in `llm-gateway.json` next to the database, written by the gateway when it starts. The salt and the key file are created on first launch. Anyone with both files can decrypt the secrets, so back them up separately. If either the salt or the key file is lost, enter the secrets again on the Settings page. The database file itself is also encrypted; see [architecture.md](../docs/architecture.md#database-models).

## Tasks

A task has runs, and each run has its own logs, folder and VM. A run has a page of its own at `#/tasks/{task}/runs/{run}` ([RunPage.tsx](src/components/task/RunPage.tsx)), which reads `GET /runs/{id}`. That request returns the task the run belongs to, so the page opens the right run even when the task in its link is stale, and `#/runs/{run}` opens it without a task in the link at all (see [Links](#links)). An unfinished run is polled; one that has ended isn't, since its result and logs can't change.

A task's instruction is shown in full on its page until it gets long: past six lines or 400 characters it's cut short with an ellipsis, and **Show full instruction** opens it with **Hide full instruction** to close it again ([TaskInstruction.tsx](src/components/task/TaskInstruction.tsx), and the limits in [instruction.ts](src/lib/instruction.ts)). A short instruction has neither button, so the page reads the same as before.

A task's status isn't stored. It's the latest run's, unless the task is waiting for a run or was cancelled before its first one (see `Task.status` in [db_models.py](../backend/src/capri/core/tasks/db_models.py)). Folders aren't deleted, so frequent schedules on large repositories can fill the disk.

The worker does as many runs at once as `Settings → General`'s **Tasks at once** says, from 1 to 10, and starts another as soon as one ends. When it's below that, it looks for tasks every minute, and scheduled tasks that are due go before one-time tasks. They don't interrupt a run.

Schedules are stored as cron with the time zone they were created in. They can run as often as every minute, and only while the app's worker is running. Times missed because it wasn't running, or was busy with another task, result in a single run. Times during the task's own run are skipped. To stop a schedule, delete its task.

## Links

The app registers the `capri` URL scheme, so `capri://task/{id}`, `capri://run/{id}` and `capri://chat/{id}` links open the task's, the run's or the chat's page, whether Capri is closed or already running ([DeepLink.tsx](src/components/app/DeepLink.tsx), [deepLink.ts](src/lib/deepLink.ts)). A link names a task, a run or a chat, never a page: the app maps a task link to `#/tasks/{id}`, a run link to `#/runs/{id}`, the run's page without a task in the link, and a chat link to `#/chats/{id}`. The plural names (`capri://tasks/{id}`, `capri://runs/{id}`, `capri://chats/{id}`) work too. An id that doesn't exist, such as a deleted task's, still opens its page, which shows the API's `Task not found`, `Run not found` or `Chat not found`. A link the app has no page for, such as `capri://settings`, gets a dialog saying so instead of a blank window. So does one whose percent-escape is malformed, such as `capri://task/task%`: `parseDeepLink` returns `null` for it rather than letting `decodeURIComponent` throw, and `useHashRoute` falls back to a new task for a hash with a malformed escape, such as `#/tasks/%E0%A4%A`, since the throw would leave nothing on screen.

The scheme is in [tauri.conf.json](src-tauri/tauri.conf.json)'s `plugins.deep-link.desktop.schemes`. macOS registers schemes when the app is built, from the bundle's `Info.plist`, not while it runs, so a link opens the [built app](#build) rather than `pnpm run app:dev`. On Windows and Linux the OS starts a new copy of the app with the link as its argument, because passing it to the running copy needs Tauri's [single-instance plugin](https://v2.tauri.app/plugin/single-instance/), which the app doesn't use.

## Sidecars

Each process has a file in [sidecar](src-tauri/src/sidecar/).

- **API:** starts when the app opens, in its own process group. When the app quits, it gets SIGTERM (in development, the whole group, so `uv run`'s child gets it too), and the group gets SIGKILL if it hasn't exited after 10 seconds. If it stops, it's started again, waiting 1, 2, 4 and 8 seconds, and given up after 5 failures in a row.
- **LLM gateway:** a launchd agent, `com.capri.desktop.llm-gateway` in `~/Library/LaunchAgents` (`com.capri.desktop.llm-gateway-dev` in development), with the worker's lifecycle. It starts first, since the API's replies and the worker's runs go through it, and it writes `llm-gateway.json` before the API reads it. It reuses its previous port and token when it can, so a run in progress reconnects after a restart.
- **Worker:** a launchd agent, `com.capri.desktop.worker` in `~/Library/LaunchAgents` (`com.capri.desktop.worker-dev` in development), so launchd restarts it if it stops. When the app quits, it removes the agent, which sends the worker SIGTERM, and kills its process group if it hasn't exited after 5 seconds. Scheduled tasks don't run while the app is closed, and a task that was due runs once when it opens. It pauses while the Mac is asleep.

When the app opens, it installs or updates the gateway and worker. The built app copies the backend to `~/Library/Application Support/com.capri.desktop/backend/<version>`, so moving or updating the app doesn't affect it. When the version changes, it stops the old gateway and worker at once, interrupting any run or reply, before it upgrades the database. In development, a separate agent runs your checkout with `uv run` and is reinstalled each time the dev app opens; the built app's worker is left alone.

Before deleting the app, remove the worker. Earlier versions also installed an `api` agent:

```sh
for role in api llm-gateway llm-gateway-dev worker worker-dev; do
  launchctl bootout "gui/$(id -u)/com.capri.desktop.$role"
  rm ~/Library/LaunchAgents/com.capri.desktop.$role.plist
done
```

## Stopping and logs

Quitting the app stops the API, the gateway and the worker, and waits for them to exit. If it asks first because something is running, the sidecars keep running until you choose **Quit**. A reply or run in progress is saved as interrupted; the worker continues the run when the app opens again.

When the worker starts again, it deletes the VMs of unfinished runs. An interrupted run continues from its last saved step, a cancelling one is marked cancelled, and one interrupted `CAPRI_MAX_INTERRUPTIONS` times (6 by default; 0 disables the limit) fails. See [lifecycle.md](../docs/lifecycle.md).

Runs can be cancelled. The run stops after the command or LLM call it's waiting for, and its VM is stopped. Branches and pull requests stay on GitHub, and the run's files are kept.

Logs are in `~/.capri/logs/` (`~/.capri-dev/logs/` in development): `api.log`, `llm-gateway.log`, `worker.log` and `migrate.log`. Each launch moves the previous log to `*.old.log`. In development, logs are also shown in the terminal. If the app can't reach the backend, check them for missing settings or database errors.

## Network access

Except for the health check (`/healthz`), API requests need `Authorization: Bearer <token>`. The app creates a new token each time it starts and passes it to the API in `CAPRI_API_TOKEN`, which the API removes from its environment. It isn't stored anywhere. This keeps out sandbox VMs, websites and other user accounts, but **not other programs that run as you**, which could read the app's memory.

To run the API without the app, choose a token:

```sh
export TOKEN=$(openssl rand -hex 32)
cd ../backend
uv run capri db migrate
CAPRI_API_TOKEN=$TOKEN uv run capri api start
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/tasks
```

By default, the API only listens on your computer (`HOST`), on port 8000 (`PORT`), and only accepts requests for `127.0.0.1` or `localhost` (`CAPRI_ALLOWED_HOSTS`, separated by commas). The desktop app always uses `127.0.0.1`, and gives the UI the address with the `api_url` command. It doesn't use HTTPS, so don't make it available on a network.

Requests go through Tauri's [HTTP plugin](https://v2.tauri.app/plugin/http-client/), so the UI doesn't work in a regular browser. To change the API's host, update [api.rs](src-tauri/src/sidecar/api.rs) and [capabilities/default.json](src-tauri/capabilities/default.json).

### Before the rename

The app was called loom.code. On its first start, Capri removes the old `com.loom-code.desktop.worker` agent and moves the old Application Support and Logs folders. Then `db migrate` moves `~/.loom-code` to `~/.capri`, renames `loom-code.db` and its key file, and deletes the old `loom-code-*` VMs (see [legacy.py](../backend/src/capri/legacy.py)).

## Icons

Edit [app-icon.svg](src-tauri/app-icon.svg), then run `pnpm tauri icon src-tauri/app-icon.svg`. Keep only `icon.png` and the icons listed in [tauri.conf.json](src-tauri/tauri.conf.json).
