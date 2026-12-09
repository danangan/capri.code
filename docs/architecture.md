# capri architecture

How the desktop app, API, worker, agent, database, and sandbox fit together.
For setup and day-to-day behavior, see [README.md](../README.md), [ui/README.md](../ui/README.md), and [backend/README.md](../backend/README.md).

The app runs the Go rewrite of the API and worker in [backend-go](../backend-go/README.md), which has the same components, HTTP API and database tables as the Python [backend](../backend/README.md). The Tauri shell runs the Python one instead when `CAPRI_BACKEND=python` (or the app's data folder has a `backend` file containing `python`). The paths below are the Python ones; [backend-go/README.md](../backend-go/README.md#layout) maps them to Go packages. Each backend keeps its own encrypted database.

## Components

```mermaid
flowchart TB
  subgraph Desktop["Tauri desktop app"]
    UI["React UI"]
    Shell["Rust shell"]
  end

  UI -->|"HTTP, bearer token"| API["FastAPI API, free port"]
  Shell -->|"sidecar"| API
  Shell -->|"launchd agent"| Worker

  API --> DB[(SQLite)]
  Worker --> DB
  API -->|"chat replies"| Agent["LangChain agent"]
  Worker -->|"task runs"| Agent
  Agent --> Sandbox["Sandbox provider"]
  Sandbox --> Lima["Lima VM"]
  Sandbox --> Folder["Workspace folder"]
  Agent --> LLM["OpenAI-compatible LLM"]
  Agent --> GitHub["GitHub REST API"]
```

| Component | Location | Responsibility |
| --- | --- | --- |
| React UI | [ui/src](../ui/src) | Tasks, chats, history, settings, skills, API integrations. Talks to the API through Tauri's HTTP plugin. |
| Tauri shell | [ui/src-tauri/src](../ui/src-tauri/src) | Runs `db migrate`, then the API as a sidecar while the app is open, and installs the worker as a launchd agent that keeps running. Creates the API token and owns the log files. |
| API | [core/app](../backend/src/capri/core/app) | FastAPI app on `127.0.0.1`, at a free port the Rust shell chooses each launch and gives the UI with `api_url`. Its routers, in [core/app/router](../backend/src/capri/core/app/router), are token-authenticated CRUD for tasks, runs, chats, settings, variables, integrations, and skills, over the services each domain package exposes. Chat replies stream in the request ([chats/service.py](../backend/src/capri/core/chats/service.py)). |
| Worker | [core/worker](../backend/src/capri/core/worker) | Does due or pending task runs on a thread, one at a time. Continues interrupted runs first, after deleting their sandboxes. |
| Agent | [core/agent](../backend/src/capri/core/agent) | `ChatAgent` (fixed chat prompt) and `TaskAgent` (default or user instructions) on a shared LangChain `create_agent` loop with tools, prompts, middleware, model selection, and the sandbox lifecycle. |
| Database | [core/db](../backend/src/capri/core/db) | SQLAlchemy store base and engine, Alembic migrations, upgrades from before Alembic, app-generated data (encryption salt). |
| Sandbox | [core/sandbox](../backend/src/capri/core/sandbox) | Chooses and implements command isolation: Lima VM or a bare workspace folder. |
| Git/GitHub | [core/git](../backend/src/capri/core/git) | Personal access token authentication, REST calls, git credential injection, and a push guard. |
| Settings | [core/settings](../backend/src/capri/core/settings) | Single-row user config: LLM, GitHub, sandbox. Secrets encrypted at rest. |
| API integrations | [core/api_integration](../backend/src/capri/core/api_integration) | APIs the agent calls with `curl` in the sandbox: name, description, base URL and an encrypted bearer token. Tools in [agent/tools/api_integration.py](../backend/src/capri/core/agent/tools/api_integration.py). |
| Skills | [core/skills](../backend/src/capri/core/skills) | Saved instruction files, extracted from text or a GitHub source, shown to the agent on demand. |
| Security | [core/security](../backend/src/capri/core/security) | Fernet encryption, secret redaction, private file permissions. |
| Entry points | [app.py](../backend/src/capri/app.py), [worker.py](../backend/src/capri/worker.py), [db.py](../backend/src/capri/db.py), [main.py](../backend/src/capri/main.py) | `api start`, `worker start` and `db migrate`. `create()` in [core/agent/chat.py](../backend/src/capri/core/agent/chat.py) and [core/agent/task.py](../backend/src/capri/core/agent/task.py) builds each agent. |

### Data namespace

Everything capri stores lives under one root, the `data_dir` setting in [core/config.py](../backend/src/capri/core/config.py): `~/.capri` for the installed app, `~/.capri-dev` for `tauri dev`. The Rust shell passes it as `CAPRI_DATA_DIR` to `db migrate`, the API and the worker's launchd agent ([utils.rs](../ui/src-tauri/src/sidecar/utils.rs)). The database, sandbox workspaces, VM names and the base-VM lock derive from it, so dev and prod never share data or clean up each other's VMs. The shell writes `api.log`, `worker.log` and `migrate.log` to `<root>/logs`, and the dev worker's launchd label ends in `-dev` so it can't replace the installed app's agent.

### Process and concurrency model

- The API and worker are separate processes sharing one SQLite file.
- One worker, and one API doing replies, at a time, enforced by an `flock` on `capri.worker.lock` and `capri.replies.lock` ([process_lock.py](../backend/src/capri/core/process_lock.py)). An API that's stopping finishes its reply's current step while the next one waits.
- One task run at a time. Chat replies run at the same time as it and as each other, each with its own VM.
- The worker scans every 60 seconds when idle. Due scheduled tasks go before one-time tasks, and a run is never interrupted by another.
- On SIGTERM, the worker marks its run `interrupted`, then kills its process group, including its commands. Ctrl-C lets the worker's current run finish.
- On SIGTERM, the API saves replies in progress as `interrupted`, then waits up to 5 seconds for their streams. The UI offers `Retry`, which sends the message again.
- On startup the worker deletes sandboxes left by unfinished runs. Cancelling ones end as cancelled. Running ones, left by a crash, become `interrupted`. Interrupted runs continue first, in the same run, from the messages saved after each step, with a note that the sandbox was replaced. A run interrupted more than 3 times fails.

### API surface

All routes except `/healthz` require `Authorization: Bearer <token>`. The Rust shell creates a new token each launch and passes it to the API in `CAPRI_API_TOKEN`; the UI gets it with the `api_token` command. `TrustedHostMiddleware` blocks DNS rebinding; CORS is limited to localhost origins.

| Prefix | Routes |
| --- | --- |
| `/tasks` | create, list, get, update, delete, bulk delete, retry, cancel, runs, logs |
| `/runs` | logs by run |
| `/chats` | create, list, get, rename, change model, send message, cancel, bulk delete, delete |
| `/config` | get, update LLM, GitHub, sandbox |
| `/api-integrations` | list, create, delete |
| `/skills` | list, extract from text, extract from GitHub, update, enable/disable, delete |
| `/models`, `/repos` | LLM model list, GitHub repository list |

## Database models

One SQLite database at `~/.capri/data/capri.db` (`~/.capri-dev` in development, see [Data namespace](#data-namespace)), accessed with the [SQLAlchemy ORM](https://docs.sqlalchemy.org/en/20/orm/). Each domain package (such as `core/chats`) has its tables in `db_models.py` and its store in `store.py`, which subclasses [`BaseStore`](../backend/src/capri/core/db/store.py). Its `service.py` uses the store with the types in `dto.py`. A router in `core/api/router/` validates requests with its own API models, converts them with `to_dto()`, and only calls the service. Fields are repeated in each layer on purpose. [core/db/metadata.py](../backend/src/capri/core/db/metadata.py) lists every table for Alembic:

- A new connection per session (`NullPool`), so API threads don't share one ([engine.py](../backend/src/capri/core/db/engine.py)).
- `_session()` begins with `BEGIN`. `_transaction()` begins with `BEGIN IMMEDIATE`, for anything that reads before it writes: a deferred transaction that has read fails at once, instead of waiting, if the other process is writing.
- Check-then-write operations that must be atomic, like `claim_reply` and `delete_task`, are single `UPDATE`/`DELETE` statements run through `rows_changed`.
- 30-second busy timeout for the other process.
- Timestamps stored as fixed-width UTC text so they sort correctly.
- The database file is `chmod 600` because `user_config` holds encrypted secrets.
- The whole file is encrypted with [SQLCipher](https://github.com/sqlcipher/sqlcipher) (the `sqlcipher3` driver). Its raw key is derived with HKDF from `capri.key`, so connections skip SQLCipher's key derivation. Without that key file, or with another one, opening it raises `DatabaseKeyError`. `db migrate` encrypts a plaintext database from an older version with `sqlcipher_export`, and the API refuses one until then. Upgrade backups are encrypted with the same key, and plaintext ones from older upgrades are deleted.

```mermaid
erDiagram
  TASKS ||--o{ RUNS : "has"
  RUNS ||--o{ LOGS : "has"
  CHATS ||--o{ CHAT_MESSAGES : "has"
```

Standalone tables: `user_config`, `api_integrations`, `skills`, `system_data`.

### tasks

[core/tasks/db_models.py](../backend/src/capri/core/tasks/db_models.py)

| Column | Notes |
| --- | --- |
| `id` | UUID |
| `title` | Optional, user-facing only. The agent never sees it. |
| `instruction` | Required. |
| `system_prompt` | Replaces the default task instructions; `NULL` keeps the default. |
| `repo`, `repos` | `repos` is a JSON array; `repo` is the first one, kept for compatibility. |
| `base_branch` | `NULL` without a repo. |
| `model` | `NULL` means the LLM server's default at run time. |
| `timeout_minutes` | Default 15, max 720. |
| `queued` | 1 when a one-time or retry run is waiting. |
| `schedule`, `timezone`, `next_run_at` | Cron, IANA zone, and the next due time. `NULL` schedule means one-time. |

A task has no stored status. It is derived at read time from its latest run: `queued` means pending, otherwise the newest run's status, otherwise scheduled or cancelled.

### runs

One row per attempt. `status` is `running`, `success`, `failed`, `cancelling`, `cancelled`, or `interrupted`. A partial unique index allows only one unfinished (running, cancelling or interrupted) run per task. `history` is the agent's messages while it's unfinished, and `interruptions` counts how often the worker stopped during it. `result` is the agent's final message; the UI parses a fenced `results` JSON block from it for labelled outcomes and finds pull request URLs.

### logs

One row per log entry, `{id, run_id, log JSON}`. `id` is the `INTEGER PRIMARY KEY` (the SQLite `rowid`) and the sequence number the UI uses for incremental polling. Logs are redacted before insert.

### chats and chat_messages

[core/chats/db_models.py](../backend/src/capri/core/chats/db_models.py)

- `chats` holds the repo set, base branch, model, and a JSON `history` (the summarized message list).
- `chat_messages` holds every message with `role`, `content`, `status`, a JSON `steps` list of tool calls, and `in_history`.
- `POST /chats` and `POST /chats/{id}/messages` stream the reply in the request, and save the message and reply together when it ends. `PATCH /chats/{id}/model` and `/repos` change the chat's settings, and its agent is rebuilt with them at the next reply.
- When a reply finishes, messages up to it are marked `in_history = 1` and the summarized history replaces the chat's `history`.

### user_config

A single row (`id = 1`) holding JSON for `llm`, `github`, `sandbox`, and `agent` (the default model). Secret fields (`llm.api_key`, `github.api_token`) are Fernet-encrypted. If a secret can't be decrypted, or a section no longer validates (such as a saved GitHub App), that whole section is dropped from the returned config so the user can re-enter it.

The Fernet key is derived from a random salt in `system_data` plus `capri.key` next to the database. Losing the salt makes existing secrets unrecoverable. Losing the key file makes the whole database unrecoverable.

### api_integrations

`id`, unique `name`, `description`, `auth_method` (only `bearer_token`), `base_url` (no trailing slash), Fernet-encrypted `secret`, and timestamps. The API never returns the secret.

The agent gets two tools while there's at least one: `discover_api_integrations` lists names, descriptions and base URLs, and `authenticated_curl` builds a `curl` command from the API's name, a path, a method, headers and a body, adds `Authorization: Bearer <secret>`, and runs it in the sandbox. It refuses URLs on another origin or outside the base path, `..` segments, and an `Authorization` header of the agent's own, and replaces the secret in the output.

### skills

`name`, `description`, `content`, `source` (file or URL), `enabled`, `updated_at`.

### system_data

Key-value store for app-generated data. Currently the encryption salt.

### Versioning and upgrades

- [Alembic](https://alembic.sqlalchemy.org/) migrations live in [db/migrations/versions](../backend/src/capri/core/db/migrations/versions). `0001_baseline` is the schema of version 8, the last before Alembic.
- The Alembic revision is the database's version. Databases from before Alembic can't be upgraded, and are refused.
- A store opening a new database migrates it to the latest revision. Opening one at any other revision raises `OutdatedDatabaseError` ([schema.py](../backend/src/capri/core/db/schema.py)).
- [schema.py](../backend/src/capri/core/db/schema.py) creates new databases, and upgrades older ones in one transaction, after backing up the file to `capri.db.before-<revision>`.
- To change a table, edit its domain's `db_models.py`, then generate a migration from `backend/` against a scratch database ([alembic.ini](../backend/alembic.ini)): `uv run alembic upgrade head && uv run alembic revision --autogenerate --rev-id 0004_<name> -m "<what changes>"`. Review it, since SQLite changes often need batch mode. `test_tables_match_the_migrations` fails until the migration matches the tables.
- The Rust shell stops a worker of another version, which marks its run `interrupted`, then runs `main db migrate`, then starts the API and worker, so nothing else uses the old tables during an upgrade. A failed upgrade rolls back and leaves the database unchanged.

## Sandbox design and implementation

The sandbox is the boundary between agent commands and the host. It is chosen per agent invocation, not per task, and it is created lazily on the first command.

### Provider protocol

[core/agent/context.py](../backend/src/capri/core/agent/context.py)

```python
class SandboxProviderProtocol(Protocol):
    instructions: str  # appended to the system prompt

    def create(self, id: str) -> None: ...
    def stop(self, id: str) -> None: ...
    def run_command(self, id: str, command: str) -> subprocess.CompletedProcess: ...
```

The id is the run's id for tasks and the chat's id for replies, because each run needs an empty folder and its own VM.

### Selection

[sandbox/provider.py](../backend/src/capri/core/sandbox/provider.py) `create_sandbox_provider` picks:

1. `sandbox.enabled == false` → `WorkspaceSandboxProvider` (no isolation).
2. Otherwise → `LimaSandboxProvider`.

### Lifecycle

- Tools call `ensure_sandbox(context)` before every command ([tools/sandbox.py](../backend/src/capri/core/agent/tools/sandbox.py)).
- Creation is guarded by a lock. `sandbox_created` is set before `create()` so a failed start is still cleaned up; `sandbox_ready` is set after.
- `agent_context`, in [context.py](../backend/src/capri/core/agent/context.py), is a context manager for a task run. On exit it calls `AgentContext.close`, which sets `closed`, so no new sandbox can start, then calls `provider.stop(id)` if one was created. A chat agent keeps one `AgentContext` across replies and closes it when `ChatService` retires the agent.
- A chat reply uses the chat id, so its folder survives between replies while its VM does not: packages installed outside the folder are lost, files inside it stay.
- Deleting a chat deletes its sandbox: `ChatService.delete_chat` calls `delete_sandbox` ([provider.py](../backend/src/capri/core/sandbox/provider.py)), which discards the VM in any state, then removes the workspace folder. A cleanup failure is logged, not raised; `cleanup-sandboxes` is the backstop.

### Lima provider

[core/sandbox/lima.py](../backend/src/capri/core/sandbox/lima.py)

- Workspace: `<data dir>/sandbox/<id>` on the host, mounted at `/Users/capri/.capri/sandbox/<id>` in the guest, so the agent never sees the host username.
- VM name: `<namespace>-sandbox-<first 12 chars of id>`, the namespace being the data dir's name without its dot (`capri`, or `capri-dev` in development). The truncation keeps Lima's Unix socket path under macOS's 104-character limit.
- `create`: `limactl clone --mount-only=<workspace>:w --set=.mounts[0].mountPoint=<guest-workspace> <base-vm> <name>`, then `limactl start`. Only the workspace is mounted, writable.
- `run_command`: `limactl shell --workdir=<guest-workspace> <name> sudo --set-home bash -lc <command>`, captured with `subprocess.run`. Commands run as root.
- `stop`: `limactl stop`, then always `limactl delete --force`.
- `discard`: `limactl delete --force` in any state, then `discard_unfinished_build()`.

### Base VM

[core/sandbox/base_vm.py](../backend/src/capri/core/sandbox/base_vm.py), [base.yaml](../backend/src/capri/core/sandbox/base.yaml)

- The base VM name is `<namespace>-base-<sha256(base.yaml)[:8]>`, so editing the template triggers a rebuild.
- Built once under an `flock` on `<data dir>/sandbox-base.lock`, because tasks, chats, and evals can need it at the same time.
- Build steps: create `<namespace>-base-building`, start with a 30-minute timeout, run a check script (gcc, git, python, pip, go, node, npm, cargo, clippy, rustfmt), stop, rename to the hashed name. On failure, delete the building VM.
- After a successful build, older base VMs of the same namespace are deleted.
- The template uses Debian 13 with `mounts: []` so Lima doesn't mount the home folder. Provisioning installs build tools, Python, Go, Node.js, and Rust, and writes `/etc/capri-sandbox` as a done marker so it doesn't reinstall on every boot.
- `discard_unfinished_build()` deletes a leftover `<namespace>-base-building` if the process that was building it was killed.

### Workspace provider (sandbox off)

[core/sandbox/workspace.py](../backend/src/capri/core/sandbox/workspace.py)

Gives each id a folder under `<data dir>/sandbox` and runs `bash -lc` directly as the current user. The environment is trimmed to `HOME`, `USER`, `LOGNAME`, `SHELL`, `TMPDIR`, locale, and `TERM`, plus:

- `PATH` with the backend's virtualenv removed, so tasks can't change the backend's packages.
- `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_TERMINAL_PROMPT=0`, and `GIT_CEILING_DIRECTORIES` pointing at the sandbox root.

There is no isolation: the agent can read and change anything the user can. The system prompt tells it not to, and the UI warns.

### Isolation boundaries and guardrails

- Lima mounts only the workspace; the home folder is not visible.
- Git credentials are injected per command as an `http.https://github.com/.extraheader`, not written to disk.
- `refused_push` in [git/command.py](../backend/src/capri/core/git/command.py) parses a shell command into git invocations and refuses force-pushes, remote branch/tag deletion, pushes without a branch, and pushes to the base or default branch. Risky git config (`alias.*`, `remote.*`, `push.*`) is refused too.
- `call_github_api` only allows `https://api.github.com`, so a prompt injection can't send the token elsewhere.
- Tool results pass through `SecretRedactionMiddleware`, which replaces detected secrets before they reach the model, and the agent is told not to use the placeholder.

### Cleanup

[core/sandbox/cleanup.py](../backend/src/capri/core/sandbox/cleanup.py), run as `uv run cleanup-sandboxes`

- Groups VMs and workspace folders by the id prefix they share.
- A sandbox is stale when its VM is missing or stopped and its last modified time is older than 24 hours (configurable with `--hours`).
- It reads the app database to keep saved chats and unfinished runs, and deletes nothing if the database can't be read.
- Previews by default; `--delete` removes the VM first, then the workspace.

### Cancellation and failure

- A run is cancelled by setting its status to `cancelling`. The agent checks it after each step and stops, so a command or LLM call in progress finishes first.
- A run that exceeds `timeout_minutes` stops the same way, and fails.
- The sandbox is stopped when the run ends. Its VM is deleted only if the worker dies during the run, by the next worker.
- Branches and pull requests already pushed stay on GitHub; the run's workspace files are kept.
