# capri backend, in Go

A rewrite of the Python [backend](../backend) in Go, and the one the desktop app runs. It's
a drop-in replacement for the HTTP API, the worker and the `db migrate` command.

To run the Python backend instead, set the `CAPRI_BACKEND` environment variable:

```sh
CAPRI_BACKEND=python ./run.sh
```

or, without an environment variable, set `CAPRI_BACKEND=python` in the app's `.env`
(`~/Library/Application Support/com.capri.desktop/.env` for the installed app,
`backend/.env` from source), or put `python` in the `backend` file in the app's data folder:

```sh
echo python > ~/.capri-dev/backend   # from source
echo python > ~/.capri/backend       # the installed app
```

`go` (the default) selects the Go backend. The choice is read when the API and
worker start, so restart the app after changing it. Switching back and forth is safe:
each backend keeps its own database.

## Run it

```sh
cd backend-go
go build -o capri-go ./cmd/capri

CAPRI_API_TOKEN=$(openssl rand -hex 16) ./capri-go api start
./capri-go worker start
./capri-go db migrate
./capri-go cleanup-sandboxes --hours 24 --delete
```

Commands:

| command | what it does |
| --- | --- |
| `api start` | the HTTP API on `HOST`/`PORT`, with `Capri`-token auth |
| `worker start` | runs due tasks, one at a time |
| `db migrate` | creates or upgrades the database |
| `cleanup-sandboxes` | deletes stale VMs and workspaces; previews without `--delete` |

The environment is the same as the Python backend's: `CAPRI_ENV_FILE`, `CAPRI_DATA_DIR`,
`HOST`, `PORT`, `CAPRI_API_TOKEN`, `DEBUG`, `GH_AUTHOR_NAME`, `GH_AUTHOR_EMAIL`, and
`CAPRI_ALLOWED_HOSTS`. The database is `CAPRI_GO_DATABASE_PATH`, which is separate from
Python's `DATABASE_PATH` on purpose.

## Layout

The packages mirror the Python modules, class for class:

| Python | Go |
| --- | --- |
| `capri/main.py`, `db.py`, `legacy.py`, `version.py` | `internal/capri/` |
| `core/config.py` | `core/config` |
| `core/db/` (engine, schema, store, orm, system_data) | `core/db` |
| `core/security/` (encryption, private_file, redaction) | `core/security` |
| `core/settings/` (dto, db_models, store, service) | `core/settings` |
| `core/chats/` (dto, db_models, store, service) | `core/chats` |
| `core/tasks/` (dto, schedule, db_models, task_store, run_store, service) | `core/tasks` |
| `core/agent/` (base, chat, task, context, log, middleware, prompts) | `core/agent` |
| `core/agent/tools/` | `core/agent/tools` |
| `core/sandbox/` (provider, base_vm, lima, limactl, workspace, cleanup) | `core/sandbox` |
| `core/git/` (command, github, dto) | `core/git` |
| `core/skills/` (dto, db_models, store, service, extractor, github, tool) | `core/skills` |
| `core/api_integration/` | `core/api_integration` |
| `core/api/` (api, token, router/*) | `core/api` |
| `core/worker/` | `core/worker` |
| `core/llm.py`, `core/context_window.py` | `core/llm.go`, `core/context_window.go`, `core/openai.go` |

Prompts are the Python strings, checked in under `core/agent/prompts/` and embedded at
build time.

## Differences from the Python backend

- **Its own database.** The Go SQLCipher binding can't read the Python one, so it uses
  `data/capri-go.db` and `data/capri-go.key` next to the Python backend's `data/capri.db`.
  Both have every table, and both are SQLCipher-encrypted; running one never upgrades or
  touches the other. The `backend` file and the data folder are shared.
- **Secret encryption.** Saved LLM/GitHub keys and API integration secrets are encrypted
  with AES-256-GCM (with a key derived from the key file and the database's salt) instead
  of Fernet. The API never returns them, like the Python one.
- **Schema.** The Alembic migrations became SQL statements in `core/db/schema.go`, with
  the same final tables and a `PRAGMA user_version` instead of `alembic_version`.
- **Shutdown.** On `SIGTERM` the worker marks the current run interrupted, cancels the
  agent's context and exits; it doesn't kill its process group. The next worker deletes
  the run's sandbox and continues it, as before.

Evals, DeepEval and the Gitea testcontainer setup stay Python-only.

## Tests

```sh
go vet ./...
go test ./...
```

The API tests run the real server against a temporary SQLCipher database and a stub
OpenAI-compatible server, covering the token check, config, chats (streaming, tool calls
and saving), skills and extraction, API integrations, and task runs with their logs.
