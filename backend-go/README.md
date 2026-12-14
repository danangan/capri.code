# Capri backend

The HTTP API, LLM gateway and worker behind Capri, in Go. The agent takes chats and tasks on GitHub repositories (answering questions, reviewing, planning or changing code) and runs its commands in a sandbox VM. Changes go to a `capri/` branch, with a pull request when asked. The desktop app bundles it as a sidecar; see [ui/README.md](../ui/README.md#sidecars).

## Run it

```sh
cd backend-go
go build -o capri-go ./cmd/capri

./capri-go db migrate
./capri-go llm-gateway start &
CAPRI_API_TOKEN=$(openssl rand -hex 16) ./capri-go api start
./capri-go worker start
```

| Command | What it does |
| --- | --- |
| `api start` | The HTTP API on `HOST`:`PORT`, which requires `Authorization: Bearer $CAPRI_API_TOKEN` |
| `llm-gateway start` | The LLM gateway, the only process that reads provider keys. The API and worker reach it through `llm-gateway.json` next to the database |
| `worker start` | Runs due tasks, as many at once as `Settings → General`'s **Tasks at once** (1 to 10) |
| `cleanup-worker start` | Deletes the VMs and folders of finished chats and task runs once they've gone unused for 24 hours |
| `db migrate` | Creates or upgrades the database |
| `cleanup-sandboxes [--hours N] [--delete]` | Deletes stale VMs and workspaces; see [Sandbox cleanup](#sandbox-cleanup) |

Settings come from the environment, then the `.env` in the working directory (or `CAPRI_ENV_FILE`); see [.env.example](.env.example) and [config.go](pkg/config/config.go). `CAPRI_DATA_DIR` is the data folder (`~/.capri` by default), and `CAPRI_GO_DATABASE_PATH` overrides the database's path inside it. Also: `HOST`, `PORT`, `CAPRI_API_TOKEN`, `DEBUG`, `GH_AUTHOR_NAME`, `GH_AUTHOR_EMAIL` and `CAPRI_ALLOWED_HOSTS`.

## Layout

[cmd/capri](cmd/capri) is the binary the app runs, [pkg/llm](pkg/llm) is the LLM client the other packages share, on [langchaingo](https://github.com/tmc/langchaingo)'s OpenAI client, and [pkg/llm_gateway](pkg/llm_gateway) is the gateway between them and the providers. Models are `<provider>/<upstream id>`. Each domain package under [pkg](pkg) has its types in `dto.go`, its [GORM](https://gorm.io) models in `db_models.go`, its store in `store.go` and its service in `service.go`. A router in [pkg/api/router](pkg/api/router) only calls the service. [docs/architecture.md](../docs/architecture.md) describes how they fit together.

Prompts are under [pkg/agent/prompts](pkg/agent/prompts), embedded at build time.

## GitHub authentication

Settings takes a personal access token: a classic token with the `repo` scope, or a fine-grained token with Contents, Pull requests and Issues write access to the repositories it should use. It's used for both the REST API and `git` over HTTPS, and is stored encrypted like the other secrets.

Agent commits are authored as `GH_AUTHOR_NAME` <`GH_AUTHOR_EMAIL`> (`Capri`, the `capri-codefactory` account, by default). The identity is set in the environment of each git command, so a repository's `user.name` or `user.email` can't override it.

## Tests

```sh
gofmt -l .
go run honnef.co/go/tools/cmd/staticcheck@2025.1.1 -tags evals ./...
go vet -tags evals ./...
go test ./...
```

CI runs the same. The API tests run the real server against a temporary SQLCipher database and a stub OpenAI-compatible server. Tests never use the app's databases (`~/.capri/data/` and `~/.capri-dev/data/`).

## Evals

End-to-end evals of the task agent and the chat agent, in [tests/evals](tests/evals), graded with [deepeval-go](https://github.com/JackDanger/deepeval-go). Each golden in [.dataset.json](tests/evals/.dataset.json) is a task on a fresh copy of a fixture repo ([repo_fixtures](tests/evals/repo_fixtures)) pushed to Gitea in a container. The agent runs in a real Lima sandbox and opens a pull request, and the repo's tests run on the PR branch in another container. It's scored on:

- **Task Completion** and **Step Efficiency**, which judge the agent's steps and the outcome.
- **Correctness**, which compares the PR diff with the golden's expected output.
- **PR Opened & Tests Pass**, which is deterministic.

They need Docker or Podman, Lima, and `tests/.test.env`:

```sh
cp tests/.test.env.example tests/.test.env   # then fill it in

go test -tags evals -timeout 2h ./tests/evals                              # both agents
go test -tags evals -timeout 1h -run 'TestTaskAgent/ledger-0$' -v ./tests/evals   # one golden
```

The evals read their models from `tests/.test.env` (or the environment), not `.env`: the agents' LLM providers from `TASK_AGENT_*` and `CHAT_AGENT_*`, and the judge from `EVAL_JUDGE_*`. Agents call OpenAI-compatible APIs only. `EVAL_JUDGE_LLM_PROVIDER` is `openai` for any OpenAI-compatible API, or `anthropic`. The steps and PR diff are shortened to fit `EVAL_JUDGE_CONTEXT_WINDOW`. Set `EVAL_TRACE_DIR` to save the steps the judges saw. Without the `evals` tag, `go test` only runs the evals' unit tests.

Their VMs are named after the data folder, `~/.capri` by default. To keep them apart from the app's, set `CAPRI_DATA_DIR` to another folder, and delete its `<folder>-sandbox-*` and `<folder>-base-*` VMs with `limactl delete` afterwards. Containers are labeled `capri-evals`; a killed run can leave some behind (`docker ps -a --filter label=capri-evals`).

## Sandbox cleanup

A finished task run keeps its VM, stopped, so the run can be retried with its files still there. `cleanup-worker start` deletes the VMs and folders of task runs and chats once they've gone unused for 24 hours. The app runs it as its own launchd agent, started and stopped with the worker's. It scans when it starts and then every hour, and keeps saved chats, unfinished runs, and VMs that aren't stopped.

A crash can also leave a folder or VM behind. `cleanup-sandboxes` does the same sweep by hand, removing the leftovers unused for 24 hours. To change the time, use `--hours`. It keeps saved chats, unfinished runs, and VMs that aren't stopped.

It uses the app's database to find the saved chats and unfinished runs. If it can't read the database, it deletes nothing. It cleans up the installed app's `~/.capri`. For the dev app's, set `CAPRI_DATA_DIR=~/.capri-dev` first.

```sh
go run ./cmd/capri cleanup-sandboxes           # preview
go run ./cmd/capri cleanup-sandboxes --delete
```
