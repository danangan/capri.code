# ADR 0001: Multiple LLM providers behind an LLM gateway sidecar

- Status: Accepted
- Date: 2026-12-14

## Context

Capri stores a single OpenAI-compatible server (`llm.api_url` and an encrypted `llm.api_key`) in the settings row ([settings/store.go](../../backend-go/pkg/settings/store.go)). The API, the chat service and the worker each read the decrypted key and call the upstream server directly ([chats/service.go](../../backend-go/pkg/chats/service.go), [worker/worker.go](../../backend-go/pkg/worker/worker.go)). Model listing and context-window detection also go straight to that server ([llm/llm.go](../../backend-go/pkg/llm/llm.go), [llm/context_window.go](../../backend-go/pkg/llm/context_window.go)).

Users want models from several providers at once, for example Anthropic and OpenCode, and want to choose any of them per chat or task.

## Decision

1. The user saves any number of **LLM providers**, each with a name, an API URL and an API key.
2. A model is identified as `<provider>/<upstream model id>`, for example `anthropic/claude-opus-5-5`. The first `/` separates the two parts, so upstream ids that contain `/` (OpenRouter's `anthropic/claude`) still work. Provider names match `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$` and are unique, ignoring case.
3. A new backend process, the **LLM gateway** (`capri llm-gateway start`, [pkg/llm_gateway](../../backend-go/pkg/llm_gateway)), is the only component that reads provider keys. It accepts OpenAI-compatible requests, resolves the provider from the model id, rewrites the model to the upstream id, adds the provider's key and forwards the request.
4. The API and the worker build agents that point at the gateway. They never handle provider keys.
5. The old single `llm` setting is not migrated. Users re-add their server as a provider. Chats and tasks that still store a model id without a provider get a gateway error until the user picks a model again.

## Architecture

```mermaid
flowchart LR
  UI["React UI"] -->|"HTTP, API token"| API
  subgraph Backend["Go backend, one SQLite file"]
    API["API"]
    Worker["Worker"]
    Gateway["LLM gateway"]
  end
  API -->|"chat agents, model list"| Gateway
  Worker -->|"task agents"| Gateway
  Gateway -->|"provider key"| P1["Provider A"]
  Gateway -->|"provider key"| P2["Provider B"]
  API -. "writes providers" .-> DB[(SQLite)]
  Gateway -. "reads providers" .-> DB
```

- Chat: UI → API (builds and runs the chat agent against the gateway) → gateway → provider.
- Task: worker (builds and runs the task agent against the gateway) → gateway → provider.

### Provider storage

| Piece | Location | Behavior |
| --- | --- | --- |
| `LLMProvider`, `SplitModel`, `FindProvider` | [settings/providers.go](../../backend-go/pkg/settings/providers.go) | Stored as the `llm_providers` section of the settings row, a JSON array with each `api_key` encrypted by the existing `SecretCipher`. A provider whose key can't be decrypted, or whose name or URL is invalid, is dropped on read so the user can re-enter it. |
| `AddProvider`, `UpdateProvider`, `DeleteProvider` | [settings/service.go](../../backend-go/pkg/settings/service.go) | An update without a key keeps the saved key only when the URL is unchanged, the same rule as the old `PUT /config/llm`, so the API can't be used to send a saved key to another server. |
| Routes | [router/providers.go](../../backend-go/pkg/api/router/providers.go) | `POST /config/providers`, `PUT /config/providers/{name}`, `DELETE /config/providers/{name}`. `GET /config` returns `providers: [{name, api_url}]`, never a key. `PUT /config/llm` is removed. |

### Gateway

| Route | Behavior |
| --- | --- |
| `GET /v1/models` | Lists every provider's `/models` in parallel. Returns OpenAI's list shape with ids prefixed by the provider name, `owned_by` set to the provider, and `context_length` when the provider reports it. Adds `errors: [{provider, message}]` for providers that failed, so the others remain usable. |
| `/v1/*` (for example `POST /v1/chat/completions`) | Reads the JSON body, splits `model`, rewrites it to the upstream id and reverse-proxies to `<provider api_url><path after /v1>` with `Authorization: Bearer <provider key>`. Responses stream through unbuffered. Answers 400 for a model without a provider and 404 for an unknown provider, in OpenAI's error shape so the agent's error message shows the reason. |
| `/healthz` | 204. |

Every route requires `Authorization: Bearer <gateway token>`. Context windows are detected per provider with the existing probes (vLLM, OpenRouter, Ollama, LM Studio, llama.cpp), cached for 60 seconds per provider URL ([llm_gateway/models.go](../../backend-go/pkg/llm_gateway/models.go)).

Provider-specific headers are handled by the gateway. Agents send `X-Capri-Session: <chat or run id>`. The gateway forwards it as `x-opencode-session` to providers whose URL contains `opencode`, and drops it for the others. [ADR 0002](0002-llm-provider-types.md) replaces the URL check with a provider type. This replaces the URL check that used to be in [agent/chat.go](../../backend-go/pkg/agent/chat.go) and [agent/task.go](../../backend-go/pkg/agent/task.go).

### Discovery and authentication

On startup the gateway writes `llm-gateway.json` next to the database, containing `{url, token}`, with mode 0600 and replaced atomically ([llm/gateway.go](../../backend-go/pkg/llm/gateway.go)). It listens on `127.0.0.1` and reuses the previous port and token when it can, so a worker run in progress reaches it again after a restart. The API and the worker read the file through `llm.LoadEndpoint` each time they build an agent or list models.

The file is tied to the database rather than to a fixed port, so the dev app (`~/.capri-dev`), the installed app (`~/.capri`) and the verify-capri harness each get their own gateway without port conflicts.

### Process lifecycle

The worker is a launchd agent that keeps running after a crash of the app ([sidecar/worker.rs](../../ui/src-tauri/src/sidecar/worker.rs)), so the gateway must stay up for as long as the worker does. It runs as a third launchd agent, `<identifier>.llm-gateway`, using the same `start_agent` and `stop_agent` functions and the same lifecycle: installed when the app opens, removed when it quits. Like the worker, it does not receive the API token.

### Model selection in the UI

`GET /models` returns the prefixed ids and adds `provider_errors: {name: message}`. `problem` is `not_configured` when no provider is saved, and `unreachable` when the gateway can't be reached or no provider answered. The model dropdown groups options under a heading for each provider and labels each option with the upstream id. The stored value is the full `provider/model` id. Settings replaces the **LLM server** card with a list of providers that can be added, edited and deleted.

## Consequences

- Provider keys leave the API and worker processes. A bug or a log line in those processes can no longer leak them.
- Each LLM request adds one local HTTP hop. Streaming isn't buffered, so the added latency is negligible.
- The gateway reads the settings row on every request, so a provider change takes effect without a restart.
- One more process to supervise, log (`llm-gateway.log`) and include in the verify-capri harness.
- Agent commands that run on the host (sandbox off) can read `llm-gateway.json` and use the gateway. They could already read the database key file next to it, so this doesn't lower the existing boundary.
- Bare model ids saved before this change stop working until the user picks a model again (decision 5).
- Context-window overrides in **Agent** settings are keyed by the full `provider/model` id.

## Alternatives considered

- **`provider-model` ids, as in `anthropic-opus-5.5`.** Rejected: both provider names and model ids contain `-`, so the id can't be split reliably.
- **Gateway inside the API process.** Rejected: the worker runs without the app, and the API would still hold every key.
- **Gateway as an app sidecar, like the API.** Rejected: it would stop with the app while the worker keeps running tasks.
- **Fixed gateway port.** Rejected: the dev app, installed app and test harness would conflict.
- **mTLS between the API and worker and the gateway.** Rejected: a certificate generated at build time ships its private key inside the app, where every install and every local process can read it. Generated per install it would prove who is on the connection, but the 0600 token already covers that same local-user boundary.
- **Migrating the old setting into a provider named `default` and prefixing stored model ids.** Rejected in favor of a clean start.

## Implementation status

Done:

- Provider storage, service, routes and tests ([settings/providers_test.go](../../backend-go/pkg/settings/providers_test.go)).
- `pkg/llm_gateway` and the `llm-gateway start` command, with tests for routing, key injection, streaming, the session header and model aggregation.
- API, chat service, worker and agents call the gateway through `llm.Endpoint`.
- The `LlmGateway` launchd agent in the Tauri shell.
- The verify-capri supervisor starts the gateway and seeds a `verify` provider; the e2e tests use `verify/verify-model`.
- UI: the providers settings card, the grouped model dropdown, `LlmGate` checking `providers`, and the API types.
- Docs: [architecture.md](../architecture.md) and the get-started page's LLM setup step.
