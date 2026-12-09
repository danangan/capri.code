# capri desktop app

[Tauri](https://v2.tauri.app) app with a React frontend. The Go [backend](../backend-go) has one process for the API (on `127.0.0.1`, at a free port the app chooses each time it starts) and one for the worker, each restarted if it stops. Set `CAPRI_BACKEND=python` in the app's environment or `.env`, or put `python` in the `backend` file in the app's data folder, to run the old Python [backend](../backend) instead. The API runs with the app, and the worker as a [launchd agent](#sidecars) that keeps running after you quit. Only tested on Apple silicon Macs.

## Development

Requires Node.js, [pnpm](https://pnpm.io/installation), [uv](https://docs.astral.sh/uv/), [Lima](https://lima-vm.io) (unless the sandbox is off), `backend/.env`, and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/), including Rust through rustup.

```sh
pnpm install
pnpm run app:dev
```

[run.sh](../run.sh) does the same, installing packages only if needed.

This runs the backend from source with `go run` (or `uv` with `CAPRI_BACKEND=python`). Restart the app to apply backend changes. It keeps its data in `~/.capri-dev` and installs its own worker agent, so it can run next to the built app.

## Build

```sh
pnpm run app:build  # output: src-tauri/target/release/bundle
```

This also packages both backends, with PyInstaller and `go build`, for the current platform only. To add a LangChain provider, include its package in [build-sidecar.sh](scripts/build-sidecar.sh).

To build and package the app as a macOS DMG and PKG, see [build](../build/README.md):

```sh
cd ../build && uv run package
```

The built app needs Lima, unless the sandbox is off. It doesn't include `.env`. On macOS, put it in `~/Library/Application Support/com.capri.desktop/`. Set `CAPRI_ENV_FILE` to use a different `.env`. After changing `.env`, restart the app.

## Landing page

A standalone marketing page lives in [landing-page](landing-page). It reuses the app's components, theme, and fonts, and has its own Vite entry.

```sh
pnpm run landing:dev     # http://localhost:5174
pnpm run landing:build   # landing-page/dist
```

See [landing-page/README.md](landing-page/README.md) for the section outline and references.

## Chat

Each chat keeps its messages, tool results and files. Long chats are summarized to fit the model's context window. The repository is optional; without one, the agent has no GitHub tools. With one, it's told to only commit, push or open pull requests when you ask, but nothing enforces that.

Replies run in the API, at the same time as tasks and as each other. Quitting the app stops a reply, which then fails. With the sandbox on, a reply that needs a VM starts one and deletes it afterwards, so packages installed outside the chat's folder aren't kept. Each reply and the task can have a VM running at the same time, so several busy chats use more memory.

## Theme

Choose System, Light or Dark in the sidebar. It's saved in the app's `localStorage`, and also changes the title bar (see [theme.ts](src/lib/theme.ts)). The colors are in [index.css](src/index.css).

## Skills

Skills are instructions for certain kinds of work. They're added from text files, or from a public GitHub repository, folder or file, without an account. The LLM set up in Settings finds the skills, so **it gets the text of those files**. Anything that looks like a secret is hidden first. Skills are only saved after you review them. Other files they mention, such as scripts, aren't added.

The agent always gets the names and descriptions of the enabled skills, and gets a skill's instructions when it needs them. Skills can ask it to run commands, so only add ones from people you trust, and read them first.

A GitHub repository is downloaded once and read in memory. It can have up to 100 files with skills, 50 MB to download, and 500 MB unpacked. Branches with a slash in their name aren't supported. Files that are too long for the default model's context window are skipped.

## Settings

Set up the LLM server, GitHub token and sandbox on the app's Settings page. Changes apply without a restart, but a running task keeps its current LLM server and sandbox. The other settings are in `.env`.

### Context windows

Each chat and task uses its model's context window ([context_window.py](../backend/src/capri/core/context_window.py)): the one set under **Settings → Agent → Context windows**, else the one the LLM server reports for the window it runs with, else 32,768 tokens. Reported windows are cached for a minute. They come from `max_model_len` (vLLM, SGLang) or `context_length` (OpenRouter) in `/v1/models`, Ollama's `/api/ps`, LM Studio's `loaded_context_length`, and llama.cpp's `/props`. A model's trained maximum isn't used, since a server often runs with less. Ollama and LM Studio only report loaded models.

### Secrets and variables

These are for other features to use, such as integrations. Secrets are encrypted like the [LLM API key](#data), and the API never returns them. Variables are saved as plain text. Neither is in the environment of the agent's commands. With the sandbox off, those commands can still read the database and its key file.

### Integrations

Integrations give the agent more tools. There are ones for Confluence, Context7, GitLab, Jira, Linear, Notion and Sentry. Each one is a template, and you can add several instances of it, such as one for each account. Each instance has its own tools, and uses the secrets and variables you choose for it. Its name is part of its tools' names. Every enabled instance can be used in every chat and task. Changes apply from the next task or chat reply, but new values are used right away. Their tools run in the backend, even with the sandbox on. To add an integration, see [integrations.md](../backend/docs/integrations.md).

### Sandbox

Each task's or chat's files are in `~/.capri/sandbox/<id>` (`~/.capri-dev/sandbox/<id>` in development). Deleting a chat deletes its folder and VM. By default, commands run as root in its own Lima VM, where that's the only shared folder, mounted at `/Users/capri/.capri/sandbox/<id>` so the agent doesn't see your macOS username. When the sandbox is off, commands run directly on your computer, starting in that folder. **The folder doesn't limit the agent then:** it can read, change or delete anything you can, including your saved keys. Only turn the sandbox off for repositories and models you trust.

VMs are clones of a Debian 13 base VM (`capri-base-<hash>`, `capri-dev-base-<hash>` in development) with Python, Go, Node.js, Rust and common build tools. The first sandbox builds it, which takes a few minutes. To change what's installed, edit [base.yaml](../backend/src/capri/core/sandbox/base.yaml) (and its copy in [backend-go](../backend-go/internal/capri/core/sandbox/base.yaml)). The next sandbox then builds a new base VM and deletes the old one.

With the sandbox off, commands don't get the backend's environment variables, and git doesn't use your git config. Your Bash login files (such as `~/.bash_profile`) still run, so anything they set is available. Task folders aren't deleted, and background processes can keep running after a task.

## Data

Tasks, chats, their queues and the settings above are in one SQLite database, `~/.capri/data/capri.db`. Development uses `~/.capri-dev/data/capri.db`, so the two can run at the same time. The app picks the root with `CAPRI_DATA_DIR`; set `DATABASE_PATH` to change just the database, but keep it on a local disk because SQLite's file locks can be unreliable on network drives.

When an update changes how tasks, runs, logs or integrations are stored, the app upgrades the database (`main db migrate`) before it starts the API and worker. It first backs up the whole database to `capri.db.before-<version>` in the same folder, which you can delete once everything works. If the upgrade fails, nothing changes. Older versions of the app can't open an upgraded database. To go back to one, quit the app and replace the database with the backup. This loses any changes made since the upgrade.

The LLM API key and GitHub private key are encrypted ([Fernet](https://cryptography.io/en/latest/fernet/)) with a key derived from a random salt in the database and `capri.key`, a random key file next to it. Both are created on first launch. Anyone with both files can decrypt the secrets, so back them up separately. If either the salt or the key file is lost, enter the secrets again on the Settings page.

## Tasks

A task has runs, and each run has its own logs, folder and VM. A task's status isn't stored. It's the latest run's, unless the task is waiting for a run or was cancelled before its first one (see [tables.py](../backend/src/capri/core/tasks/tables.py)). Folders aren't deleted, so frequent schedules on large repositories can fill the disk.

One run happens at a time. When it's idle, the worker looks for tasks every minute, and scheduled tasks that are due go before one-time tasks. They don't interrupt a run.

Schedules are stored as cron with the time zone they were created in. They can run as often as every minute, and only while the app's worker is running. Times missed because it wasn't running, or was busy with another task, result in a single run. Times during the task's own run are skipped. To stop a schedule, delete its task.

## Sidecars

Each process has a file in [sidecar](src-tauri/src/sidecar/).

- **API:** starts when the app opens, and stops when it quits. If it stops, it's started again, waiting 1, 2, 4 and 8 seconds, and given up after 5 failures in a row.
- **Worker:** a launchd agent, `com.capri.desktop.worker` in `~/Library/LaunchAgents` (`com.capri.desktop.worker-dev` in development), so scheduled tasks keep running after you quit. It starts when you log in, and launchd restarts it if it stops. It pauses while the Mac is asleep or you're logged out.

When the app opens, it installs or updates the worker. The built app copies the backend to `~/Library/Application Support/com.capri.desktop/backend/<version>`, so moving or updating the app doesn't affect it. When the version changes, it stops the old worker at once, interrupting any run or reply, before it upgrades the database. In development, a separate agent runs your checkout with `go run` (or `uv` for the Python backend) and is reinstalled each time the dev app opens; the built app's worker is left alone.

Before deleting the app, remove the worker. Earlier versions also installed an `api` agent:

```sh
for role in api worker worker-dev; do
  launchctl bootout "gui/$(id -u)/com.capri.desktop.$role"
  rm ~/Library/LaunchAgents/com.capri.desktop.$role.plist
done
```

## Stopping and logs

Quitting the app stops the API. The worker keeps running.

If a run or reply is interrupted, such as by a crash, the worker deletes its VM when it starts again, then marks it as failed, or as cancelled if it was being cancelled. It isn't retried, since it may already have opened a pull request.

Runs can be cancelled. The run stops after the command or LLM call it's waiting for, and its VM is stopped. Branches and pull requests stay on GitHub, and the run's files are kept.

Logs are in `~/.capri/logs/` (`~/.capri-dev/logs/` in development): `api.log`, `worker.log` and `migrate.log`. Each launch moves the previous log to `*.old.log`. In development, logs are also shown in the terminal. If the app can't reach the backend, check them for missing settings or database errors.

## Network access

Except for the health check (`/healthz`), API requests need `Authorization: Bearer <token>`. The app creates a new token each time it starts and passes it to the API in `CAPRI_API_TOKEN`, which the API removes from its environment. It isn't stored anywhere. This keeps out sandbox VMs, websites and other user accounts, but **not other programs that run as you**, which could read the app's memory.

To run the API without the app, choose a token:

```sh
export TOKEN=$(openssl rand -hex 32)
uv run python -m capri.main db migrate
CAPRI_API_TOKEN=$TOKEN uv run python -m capri.main api start

# or the Go backend
cd ../backend-go
go run ./cmd/capri db migrate
CAPRI_API_TOKEN=$TOKEN go run ./cmd/capri api start
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/tasks
```

By default, the API only listens on your computer (`HOST`), on port 8000 (`PORT`), and only accepts requests for `127.0.0.1` or `localhost` (`ALLOWED_HOSTS`, a JSON list). The desktop app always uses `127.0.0.1`, and gives the UI the address with the `api_url` command. It doesn't use HTTPS, so don't make it available on a network.

Requests go through Tauri's [HTTP plugin](https://v2.tauri.app/plugin/http-client/), so the UI doesn't work in a regular browser. To change the API's host, update [api.rs](src-tauri/src/sidecar/api.rs) and [capabilities/default.json](src-tauri/capabilities/default.json).

### Before the rename

The app was called loom.code. On its first start, capri removes the old `com.loom-code.desktop.worker` agent and moves the old Application Support and Logs folders. Then `db migrate` moves `~/.loom-code` to `~/.capri`, renames `loom-code.db` and its key file, and deletes the old `loom-code-*` VMs (see [legacy.py](../backend/src/capri/legacy.py)).

## Icons

Edit [app-icon.svg](src-tauri/app-icon.svg), then run `pnpm tauri icon src-tauri/app-icon.svg`. Keep only `icon.png` and the icons listed in [tauri.conf.json](src-tauri/tauri.conf.json).
