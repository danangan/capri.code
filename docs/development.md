# Hacking on Capri

## Run it from source

You'll need Node.js 22.19 or later (`nvm use` reads [.nvmrc](../.nvmrc)), [uv](https://docs.astral.sh/uv/), Rust, [Lima](https://lima-vm.io), the Xcode command line tools, and a `backend/.env` (copy `backend/.env.example` to start). Then:

```sh
./run.sh
```

The backend runs straight from your checkout with `uv run`, so restart the app to pick up backend changes.

Coming from a version before 1.0? Those used their own database, `data/capri.db`, which this backend can't read, so old chats, tasks and settings don't show up. The file is still there if you need it. The 1.x Go backend's `data/capri-go.db` carries straight over.

## Build the Mac app

```sh
cd build
uv run package   # drops a .dmg and a .pkg in build/dist
```

Signing, notarization and GitHub releases live in [build/README.md](../build/README.md).

## Checks

From `ui/`, `pnpm run lint` and `pnpm test` run the same UI checks CI runs. Backend checks are `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check src --baseline .ty.baseline.json` and `uv run pytest` from `backend/`.

## Good to know

- The LLM gateway and worker run as launchd agents while the app is open. Quitting the app stops them, and a run in progress picks up where it left off next time you open Capri. The worker naps when your Mac sleeps. The gateway is the only process that reads provider keys; the API and worker call it through `llm-gateway.json` next to the database.
- The cleanup worker is its own launchd agent, started and stopped with the worker's. Every hour it deletes the VMs and folders of task runs and chats unused for 24 hours.
- Schedules run at most once a minute. If your Mac was asleep when a run was due, it runs once when it wakes up, with no pile of catch-up runs.
- Runs at once, if you want them: `Settings → General`'s **Tasks at once** sets how many, up to 10.
- `capri://task/{id}`, `capri://run/{id}` and `capri://chat/{id}` links, and the `#/tasks/{id}`, `#/runs/{id}` and `#/chats/{id}` hashes they map to, are parsed as untrusted text: a malformed percent-escape in either is handled instead of thrown, since the app has no error boundary and a throw blanks the window ([ui/README.md](../ui/README.md#links)). macOS only registers the scheme for a built app, so they open the packaged Capri, not the one `./run.sh` starts.
- A pull request the agent opens ends with `Authored by: Capri` and links to its task and run, or its chat (`capri://tasks/{id}`, `capri://runs/{id}`, `capri://chats/{id}`). The lines are built into the system prompt by `task_run_signature` and `chat_signature` in `backend/src/capri/core/agent/signature.py`, from the rule in `prompts/PR_SIGNATURE_PROMPT.txt`, so the agent copies the ids instead of looking them up. `github.signature_ids` turns them off, leaving the author line alone. Change the shape of the signature there and in `tests/agent/test_signature.py`.
- The chat agent's `create_task` and `edit_task` tools and the API's task routes validate with the same code (`validate_task` in `backend/src/capri/core/tasks/task_fields.py`), so change the rules there once and both follow.
- `add_creds` in `backend/src/capri/core/git/guard.py` only rewrites the git invocations in a `run_github_command` command, so keep the rest of the command as the user wrote it. The scanner in `backend/src/capri/core/git/shell.py` does the quoting, redirections, variables, `$(...)` and heredocs; `tokenize` and `segments` in `backend/src/capri/core/git/command.py` build on it, so a new shell feature belongs there once. A command that runs in tests goes through `sh`, as in `backend/tests/agent/test_git_tool.py`.
- The chat agent's `list_tasks`, `get_task`, `list_task_runs`, `get_task_run`, `get_task_run_logs` and `search_task_run_logs` tools are the read-only ones a task run has (`TaskDiscoveryTools` in `backend/src/capri/core/tasks/task_discovery.py`), so a change there reaches both. They go through `TaskService`, so a chat sees only the tasks in this workspace's database.
- Tasks, chats and settings live in an encrypted SQLite database ([SQLCipher](https://github.com/sqlcipher/sqlcipher)) under `~/.capri/data`, with its key right next to it (`capri-go.db` and `capri-go.key`). Running from source uses `~/.capri-dev` instead, so dev never touches the installed app's data — and both can run at once.
- Logs are in `~/.capri/logs` (`api.log`, `llm-gateway.log`, `worker.log`, `cleanup-worker.log`, `migrate.log`), or `~/.capri-dev/logs` from source. From source they also stream to your terminal.
- The dev gateway, worker and cleanup worker are their own launchd agents, so opening the dev app doesn't replace the installed app's.

Want the deep dive? Try [architecture.md](architecture.md), [ui/README.md](../ui/README.md), and [backend/README.md](../backend/README.md).
