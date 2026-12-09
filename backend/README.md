# capri backend

The FastAPI server and worker behind capri, built with LangChain. The agent takes chats and tasks on GitHub repositories (answering questions, reviewing, planning or changing code) and runs its commands in a sandbox VM. Changes go to a `capri/` branch, with a pull request when asked.

## GitHub authentication

Settings supports either a GitHub App or a personal access token (classic or fine-grained):

- **GitHub App**: client ID and private key. The app's installation tokens are created automatically and cover every repository the app is installed on.
- **API token**: a classic token with the `repo` scope, or a fine-grained token with Contents, Pull requests, and Issues write access to the repositories it should use.

The token is used for both the REST API and `git` over HTTPS, and is stored encrypted like the other secrets.

## Local Gitea (for evals)

```sh
podman compose -f docker-compose.yaml --env-file .env up -d gitea
podman compose -f docker-compose.yaml exec -u git gitea \
  gitea admin user create --admin --username agent --password <password> --email agent@localhost
```

UI at http://localhost:3001 (override with `GITEA_HTTP_PORT`), SSH on `GITEA_SSH_PORT` (default 2222). Registration is disabled; create users with `gitea admin user create`. See [Gitea config docs](https://docs.gitea.com/administration/config-cheat-sheet) for `GITEA__section__KEY` env vars.

## Evals

End-to-end [DeepEval](https://deepeval.com/docs/getting-started) suite in [src/capri/tests/evals](src/capri/tests/evals). Each golden in `.dataset.json` is a task on a fresh copy of a fixture repo ([evals/repo_fixtures](src/capri/tests/evals/repo_fixtures)) pushed to a Gitea testcontainer; the agent runs in a real Lima sandbox and is scored on task completion, step efficiency, correctness of the PR diff, and whether the repo's tests pass on the PR branch. Requires Podman/Docker, Lima, and `.env`.

```sh
# at most 2 in parallel on 18 GB RAM (one 4 GB VM each)
uv run deepeval test run src/capri/tests/evals/test_capri.py -n 2 --identifier <purpose>

# regenerate goldens from the fixture repos
uv run python src/capri/tests/evals/generate_dataset.py
```

Tests and evals never use the app's database (`~/.capri/data/`). Each test process uses its own temporary folder, which is deleted afterwards. For evals, its database has the agent's LLM server from `LLM_BASE_URL` and `LLM_API_KEY` in `.env`.

Configure the judge with the `EVAL_JUDGE_*` settings in `.env` (see [.env.example](.env.example)). `EVAL_JUDGE_LLM_PROVIDER` is `openai` for any OpenAI-compatible API, or `anthropic`. Traces and PR diffs are shortened to fit `EVAL_JUDGE_CONTEXT_WINDOW`. Plain `pytest` skips evals.

## Sandbox cleanup

Runs leave their folders behind, and sometimes a stopped Lima VM. Deleting a chat cleans up its sandbox right away. This command removes the leftovers unused for 24 hours. To change the time, use `--hours`. It keeps saved chats, unfinished runs, and VMs that aren't stopped.

It uses the app's database to find the saved chats and unfinished runs. If it can't read the database, it deletes nothing. If the app uses a different `.env`, set `CAPRI_ENV_FILE` to that file first.

```sh
uv run cleanup-sandboxes           # preview
uv run cleanup-sandboxes --delete
```

## Implementation Phase

### Phase 1

- REST API interface
- User invoke agent via REST API interface
- Agent provision a sandbox VM to work on
- Agent pull repository into the workspace
- Agent create a solution on the workspace
- Agent create a branch, commit, and push the solution
- Agent create a pull request
- Basic agent loop
  - No validation loop
  - No human loop
  - No context manipulation

## Implementation Phase 2

- DB persistence
- Async worker architecture:
  - User create tasks, api put the task into a queue
  - Worker picks up the task and run agent to work on the task
- UI for:
  - Inspecting task statuses and see result
  - Inspecting errors
  - Inspecting sandboxes

### Implementation Phase 3

- Evaluator agent loop (extra evaluator)
- Human loop
- Building eval