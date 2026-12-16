# Capri architecture

How the desktop app, API, worker, agent, database, and sandbox fit together.
For the states chats, tasks and their sandbox VMs move through, see [lifecycle.md](lifecycle.md). For setup and day-to-day behavior, see [README.md](../README.md), [ui/README.md](../ui/README.md), and [backend/README.md](../backend/README.md).

## Components

```mermaid
flowchart TB
  subgraph Desktop["Tauri desktop app"]
    UI["React UI"]
    Shell["Rust shell"]
  end

  UI -->|"HTTP, bearer token"| API["Python API, free port"]
  Shell -->|"sidecar"| API
  Shell -->|"launchd agent"| Worker
  Shell -->|"launchd agent"| Gateway["LLM gateway"]

  API --> DB[(SQLite)]
  Worker --> DB
  API --> Gateway
  Worker --> Gateway
  API -->|"chat replies"| Agent["Agent loop"]
  Worker -->|"task runs"| Agent
  Agent --> Sandbox["Sandbox provider"]
  Sandbox --> Lima["Lima VM"]
  Sandbox --> Folder["Workspace folder"]
  Gateway -->|"provider key"| LLM["OpenAI-compatible providers"]
  Agent --> GitHub["GitHub REST API"]
```

| Component | Location | Responsibility |
| --- | --- | --- |
| React UI | [ui/src](../ui/src) | Tasks, chats, history, settings, skills, API integrations. Talks to the API through Tauri's HTTP plugin. Opens the task, run or chat a `capri://` link names, or the same page from a hash, treating both as untrusted text: a malformed percent-escape in either gets the unknown-link dialog or the fallback route rather than a throw ([deepLink.ts](../ui/src/lib/deepLink.ts), [useHashRoute.ts](../ui/src/hooks/useHashRoute.ts)). |
| Tauri shell | [ui/src-tauri/src](../ui/src-tauri/src) | Registers the `capri` URL scheme, and passes the link the app was opened with, or is asked to open, to the UI. Runs `db migrate`, then the API as a sidecar while the app is open, and installs the LLM gateway, worker and cleanup worker as launchd agents while the app is open. On quit, asks the UI to warn first while something is running, then sends them all SIGTERM and waits for them to exit. Creates the API token and owns the log files. |
| API | [core/api](../backend/src/capri/core/api) | HTTP server on `127.0.0.1`, at a free port the Rust shell chooses each launch and gives the UI with `api_url`. Its routers, in [core/api/router](../backend/src/capri/core/api/router), are token-authenticated CRUD for tasks, runs, chats, settings, API integrations, secrets and skills, plus the read-only token usage and `/status`, which says whether work is in progress, over the services each domain package exposes. Chat replies stream in the request ([chats/service.py](../backend/src/capri/core/chats/service.py)). |
| Worker | [core/worker](../backend/src/capri/core/worker) | Does due or pending task runs, as many at once as the user sets (1 to 10). Continues interrupted runs first, after stopping their sandboxes. `CleanupWorker` deletes the VMs of finished work once it has gone unused for 24 hours. |
| LLM gateway | [core/llm_gateway](../backend/src/capri/core/llm_gateway) | The only process that reads provider keys. Serves OpenAI-compatible `/v1/*` on `127.0.0.1` for the API and worker: resolves the provider from `provider/model`, rewrites the model to the upstream id, adds the provider's key and proxies the reply unbuffered. Lists every provider's models with prefixed ids and context windows. Each provider's type (`openai`, `anthropic` or `opencode-go`) picks its headers, such as Anthropic's `x-api-key` and `anthropic-version`, or OpenCode Go's `x-opencode-session` ([flavors.py](../backend/src/capri/core/llm_gateway/flavors.py), [ADR 0002](adr/0002-llm-provider-types.md)). Reads `llm-gateway.json` on startup and writes it back with its URL and token ([llm/gateway.py](../backend/src/capri/core/llm/gateway.py)). |
| Agent | [core/agent](../backend/src/capri/core/agent) | `ChatAgent` (fixed chat prompt) and `TaskAgent` (default or user instructions) on a shared tool-calling loop ([base.py](../backend/src/capri/core/agent/base.py)) run by [LangChain](https://docs.langchain.com)'s `create_agent`, with middleware that runs the tools ([middleware.py](../backend/src/capri/core/agent/middleware.py)), and with prompts, output limits, secret redaction, summarization and the sandbox lifecycle. Both prompts end with the signature that goes on the pull requests they open ([signature.py](../backend/src/capri/core/agent/signature.py)). It calls OpenAI-compatible APIs through the LLM gateway with LangChain's `ChatOpenAI`, which the app extends to keep the model's reasoning and to retry a stream whose connection dropped before it streamed anything ([chat_model.py](../backend/src/capri/core/llm/chat_model.py)). |
| Database | [core/db](../backend/src/capri/core/db) | Store base and engine, schema versions and upgrades, app-generated data (encryption salt). |
| Sandbox | [core/sandbox](../backend/src/capri/core/sandbox) | Chooses and implements command isolation: Lima VM or a bare workspace folder. |
| Git/GitHub | [core/git](../backend/src/capri/core/git) | Personal access token authentication, REST calls, git credential injection, and a push guard. |
| Settings | [core/settings](../backend/src/capri/core/settings) | Single-row user config: LLM providers, GitHub, sandbox, agent, worker, updater, quit warning. Secrets encrypted at rest. |
| API integrations | [core/api_integration](../backend/src/capri/core/api_integration) | APIs the agent calls with `curl` in the sandbox: name, description, base URL and an encrypted bearer token. Tools in [agent/tools/api_integration.py](../backend/src/capri/core/agent/tools/api_integration.py). |
| Secrets | [core/agent_secret](../backend/src/capri/core/agent_secret) | Values saved under `Settings → Secrets`, each named like an environment variable, with an encrypted value. `environment()` is what the sandbox's commands find, and the system prompt names each without its value. |
| Usage | [core/usage](../backend/src/capri/core/usage) | Sums the `input_tokens` and `output_tokens` of `runs` and `chats` per UTC day for the Usage page's chart, and over all of them for its total. A day with no use is zero. A run counts on the day it started and a chat on the day it was created; its tokens are added as its replies go. |
| Skills | [core/skills](../backend/src/capri/core/skills) | Indexes the `SKILL.md` files in folders the user picks. The agent lists, searches and reads them with `list_all_skills`, `find_skills` and `load_skills`. |
| Security | [core/security](../backend/src/capri/core/security) | AES-GCM secret encryption, secret redaction, private file permissions. |
| Entry point | [main.py](../backend/src/capri/main.py) | `api start`, `llm-gateway start`, `worker start`, `cleanup-worker start`, `db migrate` and `cleanup-sandboxes`. The worker ([worker.py](../backend/src/capri/core/worker/worker.py)) and `ChatService` build each agent against the gateway. |

### Data namespace

Everything Capri stores lives under one root, `data_dir` in [config.py](../backend/src/capri/core/config.py): `~/.capri` for the installed app, `~/.capri-dev` for `tauri dev`. The Rust shell passes it as `CAPRI_DATA_DIR` to `db migrate`, the API, and the gateway, worker and cleanup-worker launchd agents ([utils.rs](../ui/src-tauri/src/sidecar/utils.rs)). The database, sandbox workspaces, VM names and the base-VM lock derive from it, so dev and prod never share data or clean up each other's VMs. The shell writes `api.log`, `llm-gateway.log`, `worker.log`, `cleanup-worker.log` and `migrate.log` to `<root>/logs`, and the dev agents' launchd labels end in `-dev` so they can't replace the installed app's. The gateway's endpoint and token are in `llm-gateway.json` next to the database, written by the gateway and read by the API and worker ([llm/gateway.py](../backend/src/capri/core/llm/gateway.py)).

### Process and concurrency model

- The API, LLM gateway and worker are separate processes sharing one SQLite file. The gateway reads the settings row on every request, so a provider change applies without a restart.
- One worker at a time, enforced by an `flock` on `capri-go.worker.lock` next to the database ([process_lock.py](../backend/src/capri/core/worker/process_lock.py)). The cleanup worker has its own lock, `capri-go.cleanup.lock`.
- Task runs at once, up to `Settings → General`'s **Tasks at once**, from 1 to 10 (`worker.max_concurrent_runs`). Chat replies run at the same time as them and as each other, each with its own VM.
- The worker starts another run as soon as one ends, until it reaches the limit, and scans every 60 seconds when there's nothing to start. Due scheduled tasks go before one-time tasks, and a run is never interrupted by another. The limit is read for each run, so a change applies to the next one.
- On SIGTERM, the worker marks its runs `interrupted` and kills its process group, which ends their commands too, since a thread can't be stopped during a model call. Ctrl-C lets the runs in progress finish.
- On SIGTERM, the API saves replies in progress as `interrupted`, then waits up to 5 seconds for their streams. The UI offers `Retry`, which sends the message again.
- On startup the worker stops the sandboxes left by unfinished runs, keeping them for the runs to continue in. Cancelling ones end as cancelled. Running ones, left by a crash, become `interrupted`. Interrupted runs continue first, in the same run, from the messages saved after each step. A run fails once it has been interrupted `CAPRI_MAX_INTERRUPTIONS` times (6 by default, set in `.env`; 0 disables the limit).
- The cleanup worker scans when it starts and then every hour, and deletes the VMs and folders of sandboxes that are stopped or missing and unused for 24 hours. It reads the database first and deletes nothing if it can't, so a saved chat or unfinished run is never deleted. Its lifecycle is the worker's: the app's launchd agents start and stop together.

### API surface

All routes except `/healthz` require `Authorization: Bearer <token>`. The Rust shell creates a new token each launch and passes it to the API in `CAPRI_API_TOKEN`; the UI gets it with the `api_token` command. An allowed-host check (`CAPRI_ALLOWED_HOSTS`) blocks DNS rebinding; CORS is limited to localhost origins ([api.py](../backend/src/capri/core/api/api.py)).

| Prefix | Routes |
| --- | --- |
| `/tasks` | create, list, get, update, delete, bulk delete, retry, cancel, runs, and lazy token totals for one task |
| `/runs` | a run for its own page, and a page of its logs for the logs page (with optional text search), and its newest log for the activity tab |
| `/chats` | create, list, get, rename, change model, change repos, send message, cancel, bulk delete, delete |
| `/config` | get the public settings, update GitHub, sandbox, agent, worker, updater and quit warning |
| `/config/providers` | add, change and delete an LLM provider. `GET /config` returns each provider's name, type and API URL, never its key |
| `/api-integrations` | list, create, delete |
| `/secrets` | list, create, change, delete |
| `/skills` | list |
| `/skill-folders` | list, add (and index), remove, rescan all |
| `/usage` | the tokens each day for the last 7, 14 or 30 days, and the total used so far |
| `/models`, `/repos` | `provider/model` ids for every provider, with `provider_errors` and a `problem` of `not_configured` or `unreachable`, and the GitHub repository list |

Errors are `{"detail": "..."}`, as FastAPI wrote them. Validation, not-found and conflict failures keep their own status and message. An unexpected failure is answered by the app's exception handler ([api.py](../backend/src/capri/core/api/api.py)) with a generic `Internal server error` and the error, method and path in the log, so a response never echoes a path, a query or a driver's message. A router maps the errors it knows and lets the rest reach it.

## Database models

One SQLite database at `~/.capri/data/capri-go.db` (`~/.capri-dev` in development, see [Data namespace](#data-namespace)). Each domain package (such as `core/chats`) has its [SQLAlchemy](https://www.sqlalchemy.org) models in `db_models.py` and its store in `store.py`, which extends [`BaseStore`](../backend/src/capri/core/db/store.py). Its `service.py` uses the store with the types in `dto.py`. A router in `core/api/router/` validates requests and only calls the service.

- A new connection for each use, so none stays open between them ([engine.py](../backend/src/capri/core/db/engine.py)). SQLAlchemy runs on [sqlcipher3](https://github.com/coleifer/sqlcipher3) as its driver.
- `_session` and `_transaction` give the store a SQLAlchemy session. `_session` begins with `BEGIN`. `_transaction` begins with `BEGIN IMMEDIATE`, for anything that reads before it writes: a deferred transaction that has read fails at once, instead of waiting, if the other process is writing.
- Models only map rows: the schema comes from the migrations, not `create_all`. The tests in [tests/db](../backend/tests/db) check that every table has a model with the same columns and nullability.
- Check-then-write operations that must be atomic, like claiming a reply and deleting a task, are single `UPDATE`/`DELETE` statements that report the rows they changed.
- 30-second busy timeout for the other process.
- Timestamps stored as fixed-width UTC text so they sort correctly.
- The database file is `chmod 600` because `user_config` holds encrypted secrets.
- The whole file is encrypted with [SQLCipher](https://github.com/sqlcipher/sqlcipher) ([sqlcipher3](https://github.com/coleifer/sqlcipher3)). Its raw key is derived with HKDF from `capri-go.key`, so connections skip SQLCipher's key derivation. Without that key file, or with another one, opening it fails with `DatabaseKeyError`. A plaintext database is refused.

```mermaid
erDiagram
  TASKS ||--o{ RUNS : "has"
  RUNS ||--o{ LOGS : "has"
  CHATS ||--o{ CHAT_MESSAGES : "has"
```

Standalone tables: `user_config`, `api_integrations`, `skill_folders`, `skills`, `system_data`.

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
| `model` | `provider/model`. `NULL` means the first model `GET /models` lists at run time. |
| `timeout_minutes` | Default 15, max 720. |
| `queued` | 1 when a one-time or retry run is waiting. |
| `schedule`, `timezone`, `next_run_at` | Cron, IANA zone, and the next due time. `NULL` schedule means one-time. A scheduled task always has a zone: a request that sends none, or an empty string, stores `UTC`. |

A task has no stored status. It is derived at read time from its latest run: `queued` means pending, otherwise the newest run's status, otherwise scheduled or cancelled. Status-filtered task list/count queries join the latest run per task (windowed) rather than running a correlated per-task runs subquery, so filtering scales with task history without changing results. Its all-runs token totals are not part of that read; the UI loads them separately from `GET /tasks/{task_id}/tokens`, and the service caches them in the `cache` table for an hour. 

A run that records tokens or ends drops that entry (`TaskService.add_usage`, `TaskService.finish_run`), so the next read sums the runs again and the page catches up when the run ends rather than when the hour is up. The task page refreshes those totals with the task/run refresh (not on a separate interval), so the final figures appear after an active run ends without a manual reload.

### runs

One row per attempt. `model` is the model selected when the run starts, so it stays the same if the task's model changes later; it is `NULL` for runs saved before models were recorded. `status` is `running`, `success`, `failed`, `cancelling`, `cancelled`, or `interrupted`. A partial unique index allows only one unfinished (running, cancelling or interrupted) run per task. `history` is the agent's messages while it's unfinished, and `interruptions` counts how often the worker stopped during it. `input_tokens` and `output_tokens` add up every model call of the run, including summaries, and `context_tokens` is the conversation's size at the last one. A task's totals are summed from its runs when it's read. `result` is the agent's final message; the UI parses a fenced `results` JSON block from it for labelled outcomes and finds pull request URLs.

### logs

One row per log entry, `{id, run_id, log JSON}`. `id` is the `INTEGER PRIMARY KEY` (the SQLite `rowid`) and the `seq` the UI reads. Logs are redacted before insert.

`GET /runs/{id}` returns the run as its own page shows it: the fields of a task's run list (`id`, `model`, `status`, `result`, `started_at`, `finished_at` and the token counts), the model's `context_window` and the outcomes parsed from `result`, plus a `task` with the `id`, `title` and `instruction` of the task it belongs to. The run's page is reached by the run's id alone, so the task's id comes from the run rather than from the link. A run that doesn't exist is `404`.

`GET /runs/{id}/logs` pages through them like the other lists, with `limit`, `offset`, `order` (`asc`, the default, or `desc`) and an optional `search` (case-insensitive text match across the log JSON), and returns the page with the run it belongs to. The logs page reads 10 at a time rather than rendering a long run at once. `GET /runs/{id}/logs/latest` returns only the newest one, which the activity tab polls.

### chats and chat_messages

[core/chats/db_models.py](../backend/src/capri/core/chats/db_models.py)

- `chats` holds the repo set, base branch, model, and a JSON `history` (the summarized message list).
- `chats` also holds `input_tokens` and `output_tokens`, for every model call of its replies and title, and `context_tokens`, the conversation's size at the last one. The API adds the model's `context_window` to chats and runs.
- `chat_messages` holds every message with `role`, `content`, `status`, a JSON `steps` list of tool calls, and `in_history`.
- `POST /chats` and `POST /chats/{id}/messages` stream the reply in the request, and save the message and reply together when it ends. `PATCH /chats/{id}/model` and `/repos` change the chat's settings, and its agent is rebuilt with them at the next reply.
- When a reply finishes, messages up to it are marked `in_history = 1` and the summarized history replaces the chat's `history`.

### user_config

A single row (`id = 1`) holding JSON for `llm_providers` (a list of `{name, type, api_url, api_key}`), `github`, `sandbox`, `agent` (the default model and context windows), `worker`, `updater` and `quit_warning`. Secret fields (`llm_providers[].api_key`, `github.api_token`) are encrypted with AES-GCM. A provider whose key can't be decrypted, or whose name or URL is invalid, is dropped on read so the user can enter it again; the other sections follow the same rule when they no longer validate.

The encryption key is derived from a random salt in `system_data` plus `capri-go.key` next to the database. Losing the salt makes existing secrets unrecoverable. Losing the key file makes the whole database unrecoverable.

### api_integrations

`id`, unique `name`, `description`, `auth_method` (only `bearer_token`), `base_url` (no trailing slash), encrypted `secret`, and timestamps. The API never returns the secret.

The agent gets two tools while there's at least one: `discover_api_integrations` lists names, descriptions and base URLs, and `authenticated_curl` builds a `curl` command from the API's name, a path, a method, headers and a body, adds `Authorization: Bearer <secret>`, and runs it in the sandbox. It refuses URLs on another origin or outside the base path, `..` segments, and an `Authorization` header of the agent's own, and replaces the secret in the output.

### skill_folders and skills

`skill_folders` has the folders the user added: `path`, `added_at`, and `problems`, the files its last scan left out and why, as JSON. `skills` indexes the `SKILL.md` files found in them: unique `name`, `description`, `location` (the file's path), `folder`, and `last_seen_at`, when a scan last found the file. The instructions stay in the files.

[scanner.py](../backend/src/capri/core/skills/scanner.py) walks a folder up to 6 levels and 20,000 entries, skipping hidden folders, `node_modules`, `vendor`, `target`, `dist` and `build`. It reads each `SKILL.md`'s front matter: `name` (or the folder's name) and `description`. Files without them are left out, not indexed: the scan's problems are saved on the folder, so the Skills page shows the warning and the files until a later scan picks them up. A name two folders share stays with the folder added first. Every scan sets the `last_seen_at` of the skills it finds. Adding a folder indexes it, the API rescans every folder when it starts, and the Skills page has a rescan button.

The agent gets three tools while there's at least one skill: `list_all_skills`, `find_skills`, which matches every word of the search in the names and descriptions, and `load_skills`, which reads the file without its front matter, in parts that fit the context window, and lists the other files in the skill's folder. With a `file`, `load_skills` reads one of those instead ([skill_files.py](../backend/src/capri/core/skills/skill_files.py)): a text file of up to 1 MB, inside the skill's folder after resolving symbolic links, and not in a hidden folder. None uses the sandbox, so the agent can read a skill's scripts but not run them. The skill list is taken when the agent is made, but `load_skills` reads the file when called, so edits show at once. The system prompt says to search before starting, without every skill's description in it.

### Run context tools

[run_context.py](../backend/src/capri/core/tasks/run_context.py), bound in [agent/tools/tasks.py](../backend/src/capri/core/agent/tools/tasks.py)

A task run's agent can read its own run and the task's earlier ones, so a scheduled task builds on what its last run found instead of starting over. `get_current_run` returns the run's ID, its task's ID, its status, its start time and how long it has been going, and `get_previous_runs` lists the task's other runs newest first, each with its status and start and finish times, optionally filtered by status, 10 by default and never more than 50 at a time. `get_run_detail` returns one of them with its token totals and its final `result`, and refuses a run of another task. They read the database only, so they need no sandbox, and a chat gets none of them, since a chat has no run. `create_task_tools` adds them to `create_tools`, and the system prompt says they exist only when they've been added.

### Task tools

[task_tools.py](../backend/src/capri/core/tasks/task_tools.py), bound in [agent/tools/tasks.py](../backend/src/capri/core/agent/tools/tasks.py)

A chat's agent sets tasks up from what the user describes: `create_task` takes an instruction, a model, and optionally a title, repositories, a system prompt, a timeout and a schedule with a time zone, and returns the new task's ID and title. `edit_task` takes a task's ID and only the fields to change, and returns the updated task. Before either runs, the chat stream emits a confirmation request and the agent waits for the user's answer; only a confirmation applies the change, and a cancellation returns a tool result telling the agent not to retry. Both check what they're given with the same code as `POST /tasks` and `PATCH /tasks/{task_id}` ([`validate_task`](../backend/src/capri/core/tasks/task_fields.py)), so a rejected field comes back to the model as its validation message instead of being saved. They leave the task's status, pin and disabled state to their own actions, and a task run gets neither, since it edits nothing while it works. `create_chat_tools` adds them to `create_tools` when the chat service has a `TaskService`, and the system prompt names them only then. `ChatService` gets the task service from `_create_app`.

### Task discovery tools

[task_discovery.py](../backend/src/capri/core/tasks/task_discovery.py), bound in [agent/tools/tasks.py](../backend/src/capri/core/agent/tools/tasks.py)

These read-only tools let an agent find out what the tasks in the workspace are doing: `list_tasks` filters by a search, a status and scheduled or one-time tasks, `get_task` returns one task, `list_task_runs` lists a task's runs, `get_task_run` returns one run with its status, times, token totals and final result, `get_task_run_logs` returns a page of a run's logs, and `search_task_run_logs` searches one run's logs for text (case-insensitively) and returns the matching entries with their count. They read through `TaskService` and need no sandbox, and each list call is capped (20 by default, 50 or 100 at most), so they can't fill the context window. None of them changes anything.

A task run gets them to read the tasks its work depends on. A chat gets them too, alongside the tools that create and edit tasks, so a user can follow up on a task it set up ("what did that run cost?", "why did it fail?") without leaving the chat. `create_chat_tools` adds them when the chat service has a `TaskService`, and `create_task_tools` adds them to a task run. The system prompt names them only when they're bound, so a chat without a task service never promises them.

### Pull request signature

[core/agent/signature.py](../backend/src/capri/core/agent/signature.py)

Every pull request the agent opens ends with a signature, so whoever reads it can see how it was made and open the work behind it in one click:

```
Authored by: Capri
Task: [1b9d6](capri://tasks/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed)
Run: [3f2a7](capri://runs/3f2a7c10-9e4d-4b8a-8f21-1c5d6e7f8a90)
```

A task run's signature names the task it belongs to and the run itself; a chat's is one line, `Chat: [9c8b7](capri://chats/{chat id})`. The link text is the first 5 characters of the id (`signature_id`), which is for the eye only: the link carries the whole UUIDv4, so two items that start with the same 5 characters still open the right page, and the ids don't have to resolve to anything shorter. The paths are the plural `capri://tasks/`, `capri://runs/` and `capri://chats/` forms, which `parseDeepLink` reads alongside the singular ones.

The lines are rendered into the system prompt, not fetched by the agent: `task_run_signature` and `chat_signature` fill [PR_SIGNATURE_PROMPT.txt](../backend/src/capri/core/agent/prompts/PR_SIGNATURE_PROMPT.txt), which `join_prompts` appends last, so the ids are in it exactly once and the model copies them rather than looking them up. The prompt also says the signature belongs on a pull request the agent opens and nowhere else, so it doesn't end up in an issue, a comment or a commit message. `TaskAgent` takes the task's id and the run's separately, since the run's id is also its sandbox's, and a chat's prompt names its chat.

The id lines are optional: Settings → GitHub has `Task/Chat info in Pull Request`, which is on by default and saved as `github.signature_ids` (`UserConfigStore.signature_ids`). With it off, `task_run_signature` and `chat_signature` fill `{signature}` with `Authored by: Capri` alone and `{rule}` with the part of the rule about where the signature belongs, so the prompt asks for link text and full ids nowhere and the agent can't invent one. The author line is never optional. The setting is read when an agent is built, so it applies to the runs and chats that start after it changes: the chat's agent is rebuilt because the setting is part of its checksum.

Nothing enforces it: like the delivery rules, it's an instruction the model follows, so a pull request can come out without it. The ids are fixed when the agent is built, so a resumed run keeps the signature of the run it continues, and a retry is a new run with a signature of its own.

### system_data

Key-value store for app-generated data. Currently the encryption salt.

### Versioning and upgrades

- The schema is a list of SQL migrations in [schema.py](../backend/src/capri/core/db/schema.py). `PRAGMA user_version` is the database's version, and `Head` names the latest.
- A store opening a new database creates every table. Opening one at any other version fails with `OutdatedDatabaseError`.
- `db migrate` upgrades an older database in one transaction, after backing up the file to `capri-go.db.before-<Head>`.
- To change a table, append a migration to `migrations`, update `Head`, and update the domain's `db_models.py`. The tests in [tests/db](../backend/tests/db) check the models match, and those in [core/db](../backend/src/capri/core/db) check upgrades.
- The Rust shell stops a worker of another version, which marks its run `interrupted`, then runs `db migrate`, then starts the API and worker, so nothing else uses the old tables during an upgrade. A failed upgrade rolls back and leaves the database unchanged.

## Sandbox design and implementation

The sandbox is the boundary between agent commands and the host. It is chosen per agent invocation, not per task, and it is created lazily on the first command.

### Provider protocol

[core/agent/context.py](../backend/src/capri/core/agent/context.py)

```python
class SandboxProviderProtocol(Protocol):
    instructions: str  # appended to the system prompt

    def create(self, id: str) -> None: ...
    def stop(self, id: str) -> None: ...  # keeps what the sandbox holds
    def discard(self, id: str) -> None: ...  # deletes what stop keeps
    def run_command(
        self, id: str, command: str, secrets: Sequence[SecretEnv] = ()
    ) -> subprocess.CompletedProcess: ...
```

The id is the run's id for tasks and the chat's id for replies, because each run needs an empty folder and its own VM.

### Selection

`create_sandbox_provider` in [provider.py](../backend/src/capri/core/sandbox/provider.py) picks:

1. `sandbox.enabled == false` → `WorkspaceSandboxProvider` (no isolation).
2. Otherwise → `LimaSandboxProvider`.

### Lifecycle

- Tools call `ensure_sandbox(context)` before every command ([tools/sandbox.py](../backend/src/capri/core/agent/tools/sandbox.py)).
- Creation is guarded by a lock. `sandbox_created` is set before `create()` so a failed start is still cleaned up; `sandbox_ready` is set after.
- A task run closes its `AgentContext` ([context.py](../backend/src/capri/core/agent/context.py)) when it ends. `close` sets `closed`, so no new sandbox can start, then calls `provider.stop(id)` if one was created, keeping the VM for a run that continues. A chat agent keeps one `AgentContext` across replies and closes it when `ChatService` retires the agent, which calls `provider.discard(id)` instead: the chat uses the same name for its next VM.
- A chat reply uses the chat id, so its folder survives between replies while its VM does not: packages installed outside the folder are lost, files inside it stay.
- A task run's VM is kept when the run ends, so the run's files outside the workspace mount, such as installed packages, are still there to retry or continue with. The cleanup worker deletes it, with its folder, once neither has been used for 24 hours.
- Deleting a chat deletes its sandbox: `ChatService.delete_chat` calls `delete_sandbox` ([provider.py](../backend/src/capri/core/sandbox/provider.py)), which discards the VM in any state, then removes the workspace folder. A cleanup failure is logged, not raised; `cleanup-sandboxes` is the backstop.
- The saved secrets go to the provider just before it creates the sandbox, from `AgentContext.secrets`, which the worker fills when a run starts and `ChatService` when it builds an agent. The workspace provider doesn't set them, since its commands run on the user's computer.

### Lima provider

[core/sandbox/lima.py](../backend/src/capri/core/sandbox/lima.py)

- Workspace: `<data dir>/sandbox/<id>` on the host, mounted at `/Users/capri/.capri/sandbox/<id>` in the guest, so the agent never sees the host username.
- VM name: `<namespace>-sandbox-<first 12 chars of id>`, the namespace being the data dir's name without its dot (`capri`, or `capri-dev` in development). The truncation keeps Lima's Unix socket path under macOS's 104-character limit.
- `create`: `limactl clone --mount-only=<workspace>:w --set=.mounts[0].mountPoint=<guest-workspace> <base-vm> <name>`, then `limactl start`. Only the workspace is mounted, writable.
- `run_command`: `limactl shell --workdir=<guest-workspace> <name> sudo --set-home bash -lc <command>`, with its output captured. Commands run as root.
- The saved secrets reach that shell over stdin, as `export NAME='value'`, which the command's shell evaluates before it runs the command. So they aren't in the command line, which `ps` shows. A value the output holds is replaced with `redact_values` before the agent sees it, as well as by `redact`. A tool's own secret, such as `run_gh_command`'s `GH_TOKEN` or `authenticated_curl`'s bearer token, reaches its one command the same way.
- `stop`: `limactl stop`, which keeps the VM's disk. A VM that isn't there, or is already stopped, is left alone. It's what `provider.stop` and the workspace provider's no-op stand for.
- `discard`: `limactl delete --force` in any state, then `discard_unfinished_build()`.
- `create` starts a VM that already exists for the id instead of cloning one, so a VM a cleanup worker hasn't deleted yet is reused with its disk.

### Base VM

[core/sandbox/base_vm.py](../backend/src/capri/core/sandbox/base_vm.py), [base.yaml](../backend/src/capri/core/sandbox/base.yaml)

- The base VM name is `<namespace>-base-<sha256(base.yaml)[:8]>`, so editing the template triggers a rebuild.
- Built once under an `flock` on `<data dir>/sandbox-base.lock`, because tasks, chats, and evals can need it at the same time.
- Build steps: create `<namespace>-base-building`, start with a 30-minute timeout, run a check script (gcc, git, gh, python, pip, go, node, npm, pnpm, cargo, clippy, rustfmt), stop, rename to the hashed name. On failure, delete the building VM.
- After a successful build, older base VMs of the same namespace are deleted.
- The template uses Debian 13 with `mounts: []` so Lima doesn't mount the home folder. Provisioning installs build tools, Python, Go, Node.js with pnpm, and Rust, and writes `/etc/capri-sandbox` as a done marker so it doesn't reinstall on every boot.
- `discard_unfinished_build()` deletes a leftover `<namespace>-base-building` if the process that was building it was killed.

### Workspace provider (sandbox off)

[core/sandbox/workspace.py](../backend/src/capri/core/sandbox/workspace.py)

Gives each id a folder under `<data dir>/sandbox` and runs `bash -lc` directly as the current user. The environment is trimmed to `HOME`, `USER`, `LOGNAME`, `SHELL`, `TMPDIR`, locale, and `TERM`, plus:

- `PATH`, or `/usr/bin:/bin` without one.
- `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_TERMINAL_PROMPT=0`, and `GIT_CEILING_DIRECTORIES` pointing at the sandbox root.

There is no isolation: the agent can read and change anything the user can. The system prompt tells it not to, and the UI warns.

### Isolation boundaries and guardrails

- Lima mounts only the workspace; the home folder is not visible.
- Git credentials are injected per command as an `http.https://github.com/.extraheader`, not written to disk.
- Every commit is authored as `GH_AUTHOR_NAME` <`GH_AUTHOR_EMAIL`> (`Capri` <`367173893+capri-bot@users.noreply.github.com`> by default). `run_github_command` runs each git command under `env GIT_AUTHOR_*=… GIT_COMMITTER_*=…`, which beats any `user.name` or `user.email` from config or `-c`, and refuses `--author` and git run through another command or path (`sudo git`, `/usr/bin/git`, `bash -c "git …"`), using `_mentions_git` to read the words the `Words` scanner splits out rather than the raw text, so quoting or escaping a letter of the name (`g"i"t`, `g\it`, `'g'it`, `$'\147\151\164'`) doesn't hide it, and neither does the same name one quoting deeper, as in `bash -c "g'i't push"`. `run_command` runs git commands as written, without credentials or the identity rewriting. The base VM also sets the default identity in root's global git config, for tools that run git themselves.
- `run_github_command` rewrites only its git invocations and leaves the rest of the command as it was written, so redirections (`> file`, `2>&1`), globs, `$VAR`, `$(...)` and non-git commands still work. Each invocation keeps its own arguments exactly as written and gets the identity or credential arguments in front of its name: `add_creds` splices them in, and the `Words` scanner in [git/shell.py](../backend/src/capri/core/git/shell.py) records where each word starts, quoting and substitutions included ([tools/git.py](../backend/src/capri/core/agent/tools/git.py)).
- `refused_push` in [git/command.py](../backend/src/capri/core/git/command.py) parses a shell command into git invocations with the shell scanner in [git/shell.py](../backend/src/capri/core/git/shell.py) and refuses force-pushes, remote branch/tag deletion, pushes without a branch, and pushes to the base or default branch. Risky git config (`alias.*`, `remote.*`, `push.*`) is refused too. A newline is kept as the operator it is, so `git status`, a newline, then `git push --force origin main` is two commands and the push is refused, and a heredoc's body is dropped as data, since a push written inside one never runs. The whole command is stepped over first (`command_start`): a leading `NAME=value` assignment, and a keyword such as the `then` in `if true; then git push ...; fi` or the `do` in `for f in *.go; do git add "$f"; done`, so both are read as the commands they are. `command_start` uses the same `keywords` list as `command_start`, so the guard and `add_creds` agree on where a command starts, and only the command's own name is found this way, with the rest of the segment left as written.
- `call_github_api` only allows `https://api.github.com`, so a prompt injection can't send the token elsewhere.
- `run_command` ([tools/sandbox.py](../backend/src/capri/core/agent/tools/sandbox.py)) runs any shell command, including `git` and `gh`, with no credentials or identity rewriting. The command tools strip one pair of quotes around a whole command, or around a `gh` argument, since some models add them even though nothing runs through a shell.
- `run_gh_command` ([gh.py](../backend/src/capri/core/agent/tools/gh.py)) runs `gh` with `GH_TOKEN` set for that one process, in an empty temporary folder with a new `GH_CONFIG_DIR` and no git config. Arguments aren't run through a shell. Only built-in commands are allowed, so aliases and extensions can't run with the token, and `--hostname`, `repo clone/fork/sync/delete` and `pr checkout` are refused. `pr merge` is allowed, so a run can squash-merge its own pull request, with the GitHub rules still applying; it can't pass `--hostname` or reach another host. As with git's credentials, commands run as root in the VM, so this keeps the token off disk and out of other commands, but an agent determined to replace the `gh` binary could still read it.
- Tool results pass through `redact` ([middleware.py](../backend/src/capri/core/agent/middleware.py)), which replaces detected secrets before they reach the model, and the agent is told not to use the placeholder.

### Cleanup

[core/sandbox/cleanup.py](../backend/src/capri/core/sandbox/cleanup.py), run by the cleanup worker and as `cleanup-sandboxes`

- Groups VMs and workspace folders by the id prefix they share.
- A sandbox is stale when its VM is missing or stopped and its last modified time is older than 24 hours (configurable with `--hours`). A running VM is never stale.
- It reads the app database to keep saved chats and unfinished runs, and deletes nothing if the database can't be read.
- `delete_stale_sandboxes` is what the cleanup worker runs: it deletes the stale VMs, then their workspaces, and returns their keys.
- `cleanup-sandboxes` previews by default; `--delete` removes the VM first, then the workspace. It's the manual backstop.

### Cleanup worker

[core/worker/cleanup.py](../backend/src/capri/core/worker/cleanup.py), run as `cleanup-worker start`

- Scans when it starts, then every hour, keeping what has been used in the last 24 hours and deleting what hasn't.
- One at a time, under an `flock` on `capri-go.cleanup.lock` next to the database, like the worker.
- A scan that fails, such as on a database another process is writing, is logged and retried at the next tick, so one failure doesn't end the process.
- On SIGTERM it lets the scan in progress finish, so no sandbox is left half deleted. The app runs it as its own launchd agent, started and stopped with the worker's ([worker.rs](../ui/src-tauri/src/sidecar/worker.rs)).

### Cancellation and failure

- A run is cancelled by setting its status to `cancelling`. The agent checks it after each step and stops, so a command or LLM call in progress finishes first.
- A run that exceeds `timeout_minutes` stops the same way, and fails.
- The sandbox is stopped when the run ends, and its VM is kept for a run that continues or is retried. The next worker stops the VMs of runs it finds unfinished, and the cleanup worker deletes any stopped for 24 hours.
- Branches and pull requests already pushed stay on GitHub; the run's workspace files are kept.
