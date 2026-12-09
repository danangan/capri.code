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

End-to-end [DeepEval](https://deepeval.com/docs/getting-started) suites for the [task agent](tests/evals/test_task_agent.py) and the [chat agent](tests/evals/test_chat_agent.py). Each golden in `.dataset.json` is a task on a fresh copy of a fixture repo ([repo_fixtures](tests/evals/repo_fixtures)) pushed to a Gitea testcontainer; the agent runs in a real Lima sandbox and is scored on task completion, step efficiency, correctness of the PR diff, and whether the repo's tests pass on the PR branch. Requires Podman/Docker, Lima, and `tests/.test.env`.

```sh
cp tests/.test.env.example tests/.test.env   # then fill it in

# at most 2 in parallel on 18 GB RAM (one 4 GB VM each)
uv run deepeval test run tests/evals/test_task_agent.py -n 2 --identifier <purpose>
uv run deepeval test run tests/evals/test_chat_agent.py

# regenerate goldens from the fixture repos
uv run python tests/evals/generate_dataset.py
```

The evals read their models from [tests/.test.env](tests/.test.env.example), not `.env`: the agents' LLM servers from `TASK_AGENT_*` and `CHAT_AGENT_*`, and the judge from `EVAL_JUDGE_*`. Agents call OpenAI-compatible APIs only. `EVAL_JUDGE_LLM_PROVIDER` is `openai` for any OpenAI-compatible API, or `anthropic`. Traces and PR diffs are shortened to fit `EVAL_JUDGE_CONTEXT_WINDOW`. Plain `pytest` skips evals.

Tests and evals never use the app's databases (`~/.capri/data/` and `~/.capri-dev/data/`). Each test process uses its own temporary folder, which is deleted afterwards.

## Sandbox cleanup

Runs leave their folders behind, and sometimes a stopped Lima VM. Deleting a chat cleans up its sandbox right away. This command removes the leftovers unused for 24 hours. To change the time, use `--hours`. It keeps saved chats, unfinished runs, and VMs that aren't stopped.

It uses the app's database to find the saved chats and unfinished runs. If it can't read the database, it deletes nothing. It cleans up the installed app's `~/.capri`. For the dev app's, set `CAPRI_DATA_DIR=~/.capri-dev` first.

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