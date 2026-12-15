# Porting backend-go to Python

Temporary: delete with `backend-go/` when the last phase lands.

The current Go code is the spec and its tests are the acceptance tests. `backend/` was restored
from `12af393^`, so it lacks the 143 Go commits since (`git log 12af393..main -- backend-go`).
Port package by package, not commit by commit.

Rules:
- The database must stay interchangeable with Go's: `PRAGMA user_version` and the same 14
  migrations (`backend-go/pkg/db/schema.go`), not Alembic.
- HTTP routes, status codes, JSON shapes and error messages match `backend-go/pkg/api/router`.
- CLI matches `backend-go/cmd/capri`: `capri api start | llm-gateway start | worker start |
  cleanup-worker start | db migrate | cleanup-sandboxes`, since the Tauri app runs those.
- Each phase ends with its Go tests ported to pytest and passing, then one commit.

| # | Phase | Go packages | Status |
|---|-------|-------------|--------|
| 1 | DB: user_version migrations 0001–0014, models, cache store | db | done |
| 2 | Config, logging, version, security | config, logging, version, security | done |
| 3 | Settings: providers, GitHub, worker, updater, quit warning, agent | settings | done |
| 4 | API integrations, agent secrets, skill folders | api_integration, agent_secret, skills | done (secrets reach the sandbox in 10) |
| 5 | LLM client, context windows, LLM gateway sidecar | llm, llm_gateway | done (config and model routes too; streaming retries in 11) |
| 6 | Tasks: stores, service, cron schedule, discovery, run context | tasks | done (task routes too; tool bindings in 11) |
| 7 | Usage | usage | done (route too) |
| 8 | Chats: service, confirmations, pinning, tokens | chats | done (routes and Go-format history too; task tools and secrets reach the chat agent in 11) |
| 9 | Git and GitHub | git | done (shell parser, push and identity guards, httpx GitHub client) |
| 10 | Sandbox: Lima, kept VM, cleanup | sandbox | done (secrets reach commands, which backend-go's `unset` prevented; wired to tools in 11) |
| 11 | Agent and tools on LangChain | agent, agent/tools | done (Go-style tool bindings run by middleware; Go's summarizer, prompts, logs and history formats) |
| 12 | Worker and cleanup worker | worker | done (runs in threads up to the limit; SIGTERM marks runs interrupted and kills the process group, since a thread can't be cancelled mid-call; CLI entry in 14) |
| 13 | API routers and app, ported `api_test.go` | api, api/router | done (adds /secrets, /pinned/order, /status; JSON host and internal errors) |
| 14 | CLI entry points | cmd/capri, cmd/dbquery | done (`capri` script and `python -m capri.dbquery`) |
| 15 | Evals on deepeval | tests/evals | done (already deepeval; updated to the new agent APIs and Go's author identity. Collects; not run here, as it needs Docker, Lima and LLM keys) |
| 16 | Packaging: PyInstaller sidecar, Tauri, CI, docs, skills; delete backend-go | — | todo |

